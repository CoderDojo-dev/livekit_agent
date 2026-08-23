"""Typed client to the context-service (Customer 360 + identity + read paths).

Each method degrades gracefully: a context-service outage returns None / [] / False rather
than crashing the call.
"""
from __future__ import annotations

import logging
from functools import lru_cache

import httpx
from config import get_settings
from session.customer_context import CustomerContext

from observability_kit import inject_trace_context
from service_auth import internal_headers

logger = logging.getLogger(__name__)


class ContextClient:
    """Pre-fetch the caller snapshot, run identity checks, and read invoices/balance."""

    def __init__(self, base_url: str, timeout: float = 3.0) -> None:
        self._client = httpx.AsyncClient(base_url=base_url, timeout=timeout, headers=internal_headers())

    async def get_snapshot(self, msisdn: str) -> CustomerContext | None:
        """Return the caller's CustomerContext, or None if unknown/unavailable."""
        try:
            resp = await self._client.get(f"/context/{msisdn}", headers=inject_trace_context())
            if resp.status_code == 404:
                return None
            resp.raise_for_status()
            return CustomerContext.from_snapshot(resp.json())
        except httpx.HTTPError as exc:
            logger.warning("context prefetch failed for %s: %s", msisdn, exc)
            return None

    async def verify_identity(
        self,
        customer_id: str,
        answer: str,
        call_session_id: str,
    ) -> dict:
        """Run persisted, customer-bound CIN verification."""
        try:
            resp = await self._client.post(
                "/verify-identity",
                json={
                    "customer_id": customer_id,
                    "call_session_id": call_session_id,
                    "answer": answer,
                },
                headers=inject_trace_context(),
            )
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPError as exc:
            logger.warning(
                "identity verification call failed for %s: %s",
                customer_id,
                exc,
            )
            return {
                "verified": False,
                "status": "failed",
                "reason": "context_service_unavailable",
            }

    async def get_invoices(self, customer_id: str) -> list[dict]:
        """Return the caller's invoices (read-only, CDC section 5.1); [] on error."""
        try:
            resp = await self._client.get(f"/billing/{customer_id}/invoices", headers=inject_trace_context())
            resp.raise_for_status()
            return resp.json().get("invoices", [])
        except httpx.HTTPError as exc:
            logger.warning("invoice read failed for %s: %s", customer_id, exc)
            return []

    async def get_balance(self, customer_id: str) -> dict | None:
        """Return the caller's prepaid balance, or None if absent/unavailable."""
        try:
            resp = await self._client.get(f"/balance/{customer_id}", headers=inject_trace_context())
            if resp.status_code == 404:
                return None
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPError as exc:
            logger.warning("balance read failed for %s: %s", customer_id, exc)
            return None

    async def _get_json(self, path: str, label: str, default):
        """GET ``path`` and return its JSON, degrading to ``default`` rather than crashing a call.

        Every read below is advisory: the caller is on the phone, and a context-service blip must
        produce "I could not pull that up" rather than a dropped call. 404 is a legitimate empty
        answer, not an error.
        """
        try:
            resp = await self._client.get(path, headers=inject_trace_context())
            if resp.status_code == 404:
                return default
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPError as exc:
            logger.warning("%s failed: %s", label, exc)
            return default

    async def get_invoice_comparison(self, customer_id: str) -> dict:
        """Latest invoice vs the previous one, with per-charge-type drivers (UC-FAC-02)."""
        return await self._get_json(
            f"/billing/{customer_id}/invoices/comparison",
            f"invoice comparison for {customer_id}",
            {"available": False, "reason": "context_service_unavailable"},
        )

    async def get_duplicate_report(self, customer_id: str) -> dict:
        """Suspected double billing across recent invoices and payments (UC-FAC-03)."""
        return await self._get_json(
            f"/billing/{customer_id}/duplicates",
            f"duplicate scan for {customer_id}",
            {"signals": [], "invoices_checked": 0, "payments_checked": 0},
        )

    async def get_payments(self, customer_id: str) -> list[dict]:
        """Payment history, most recent first (UC-FAC-08); [] on error."""
        data = await self._get_json(
            f"/billing/{customer_id}/payments", f"payment history for {customer_id}", {}
        )
        return data.get("payments", [])

    async def get_payment_plans(self, customer_id: str) -> list[dict]:
        """Open payment plans with their dated schedule (UC-FAC-05); [] on error."""
        data = await self._get_json(
            f"/billing/{customer_id}/plans", f"payment plans for {customer_id}", {}
        )
        return data.get("plans", [])

    async def get_disputes(self, customer_id: str) -> list[dict]:
        """The caller's billing disputes, newest first (UC-FAC-07); [] on error."""
        data = await self._get_json(
            f"/billing/{customer_id}/disputes", f"disputes for {customer_id}", {}
        )
        return data.get("disputes", [])

    async def get_recharges(self, customer_id: str) -> list[dict]:
        """Top-up history including failed attempts (UC-SUP-06); [] on error."""
        data = await self._get_json(
            f"/ocs/{customer_id}/recharges", f"recharge history for {customer_id}", {}
        )
        return data.get("recharges", [])

    async def get_diagnostics(self, customer_id: str) -> dict | None:
        """Every account-side signal bearing on a connectivity/SIM complaint (UC-SUP-01/04).

        None means "we could not look", which the ranker must treat differently from "nothing
        wrong" - telling a caller their account is fine when the read failed is the exact lie the
        NMS client already refuses to tell about the network.
        """
        return await self._get_json(
            f"/diagnostics/{customer_id}", f"diagnostics for {customer_id}", None
        )

    async def get_caller_memory(self, customer_id: str) -> dict:
        """The returning-caller brief; {} when unavailable, which yields no instruction block."""
        return await self._get_json(
            f"/memory/{customer_id}", f"caller memory for {customer_id}", {}
        )

    async def aclose(self) -> None:
        await self._client.aclose()


@lru_cache
def get_context_client() -> ContextClient:
    """Return a cached ContextClient bound to the configured context-service URL."""
    return ContextClient(get_settings().context_service_url)
