"""notification-service entrypoint (CDC section 4.10): outbound written confirmations."""
from __future__ import annotations

import asyncio
import contextlib
import logging

from fastapi import Depends, FastAPI

from notification_service.channels import channel_status, verify_credentials
from notification_service.reconcile import interval_seconds, reconcile_pending
from notification_service.schemas import NotifyRequest, NotifyResponse
from notification_service.service import NotificationService
from observability_kit import configure_tracer, instrument_app
from service_auth import require_internal_key

logger = logging.getLogger(__name__)

app = FastAPI(title="notification-service", dependencies=[Depends(require_internal_key)])

# Correlation id on every request and log line, Prometheus metrics on /metrics, and OTel
# tracing when an OTLP endpoint is configured. One call; each layer degrades to a
# pass-through when its dependency is absent.
configure_tracer("notification-service")
instrument_app(app, "notification-service")
_service = NotificationService()


@app.get("/health")
async def health() -> dict:
    """Liveness probe with per-channel configuration status."""
    info: dict[str, object] = {"status": "ok"}
    info.update(channel_status())
    return info


@app.post("/notify", response_model=NotifyResponse)
async def notify(req: NotifyRequest) -> NotifyResponse:
    """Send one localized written confirmation."""
    return await _service.notify(req)


@app.get("/health/credentials", tags=["health"])
async def health_credentials() -> dict:
    """Live credential probe. Slow on purpose: never call it from a readiness probe."""
    return await verify_credentials()


@app.get("/sent")
async def sent() -> dict:
    """List confirmations sent so far (demo/inspection)."""
    return {"sent": _service.sent}


@app.post("/reconcile", tags=["health"])
async def reconcile() -> dict:
    """Resolve accepted messages to their real outcome, now, and report the tally.

    The same pass the background loop runs, exposed so a test or an operator does
    not have to wait for the next tick to see a delivery confirmed.
    """
    return await reconcile_pending()


@app.on_event("startup")
async def _start_reconciler() -> None:
    """Ask the provider what became of accepted messages, on a timer.

    This is what stands in for a Twilio status callback. A callback would need a
    public URL this deployment does not have; the message id we already store
    means the outcome can be fetched with an ordinary outbound call instead. See
    notification_service.reconcile for the full reasoning.
    """
    interval = interval_seconds()
    if interval <= 0:
        logger.info("notification reconciler disabled (NOTIFICATION_RECONCILE_INTERVAL_S=0)")
        return

    async def _loop() -> None:
        while True:
            await asyncio.sleep(interval)
            try:
                await reconcile_pending()
            except Exception:
                # A reconcile pass is best-effort housekeeping. It must never be
                # the reason this service stops accepting sends.
                logger.exception("notification reconcile pass failed")

    app.state.reconciler = asyncio.create_task(_loop(), name="notification-reconciler")
    logger.info("notification reconciler started (every %.0fs)", interval)


@app.on_event("shutdown")
async def _stop_reconciler() -> None:
    task = getattr(app.state, "reconciler", None)
    if task is None:
        return
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


def run() -> None:
    """Console-script entrypoint: `notification-service` (see [project.scripts]). Serves on :8106."""
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8106)
