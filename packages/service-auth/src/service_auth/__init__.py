"""Internal service-to-service authentication (report item 17).

A single shared key (`INTERNAL_API_KEY`) gates the *internal* services. It is intentionally
**opt-in**: if the env var is unset (dev / tests), the dependency is a no-op and clients send no
header - so nothing breaks locally. In staging/prod, set the key everywhere and every internal call
must present `X-API-Key`. `/health` is always allowed so container probes keep working.

`/metrics` is allowed on the same footing, and for the same reason: the thing that reads it is
infrastructure, not a caller. Prometheus scrape configs could not send an arbitrary header at all
before 2.49, and a metrics endpoint that needs a secret is one nobody scrapes.

That is only defensible because of what the exposition contains. Every label in
`observability_kit.metrics` is a bounded vocabulary - route TEMPLATES from the router, verdicts
and statuses from CHECK constraints, action types from an allowlist - and `_bounded` truncates
anything else. No customer id, no msisdn, no amount, no free text ever reaches a label. The
exposition reveals traffic shape, which is what it is for; it reveals nothing about a customer.

The ports these services listen on are bound to 127.0.0.1 in compose, so this is reachable from
the host and the internal network, not from outside.
"""
from __future__ import annotations

import os

from fastapi import Header, HTTPException, Request

# Paths infrastructure reaches rather than callers: container probes and the metrics scrape.
_HEALTH_PATHS = {"/health", "/healthz", "/livez", "/readyz", "/metrics"}


def _expected_key() -> str | None:
    return os.getenv("INTERNAL_API_KEY")


def require_internal_key(request: Request, x_api_key: str | None = Header(default=None)) -> None:
    """FastAPI dependency: 403 unless `X-API-Key` matches. No-op when the key is unset (dev)."""
    expected = _expected_key()
    if not expected:
        return  # auth disabled in dev / tests
    if request.url.path in _HEALTH_PATHS:
        return
    if x_api_key != expected:
        raise HTTPException(status_code=403, detail="forbidden: invalid internal key")


def internal_headers() -> dict[str, str]:
    """Headers a client should send to an internal service ({} when auth is disabled)."""
    key = _expected_key()
    return {"X-API-Key": key} if key else {}