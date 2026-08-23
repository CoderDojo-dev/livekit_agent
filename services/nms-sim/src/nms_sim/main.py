"""NMS/OSS simulator service (dev-only, but a REAL projection of oss.outages).

Implements the exact endpoint the LiveNmsAdapter calls, so the platform runs in
CONNECTOR_MODE=live against this service with no code change - and in production the same adapter
points at the carrier's NMS/OSS by swapping NMS_ADAPTER_URL. It never fabricates an incident: it
reports exactly what is in oss.outages, and 'operational' when there is nothing active.

Endpoint (adapter contract):
  GET /network-status?area=<area>  -> {"area","status","outages":[...]}
"""
from __future__ import annotations

import logging
import os

from fastapi import Depends, FastAPI

from nms_sim import geo_resolver, incidents
from observability_kit import configure_tracer, instrument_app
from persistence.engine import session_scope
from service_auth import require_internal_key

logger = logging.getLogger(__name__)
app = FastAPI(title="nms-sim", dependencies=[Depends(require_internal_key)])

# Correlation id on every request and log line, Prometheus metrics on /metrics, and OTel
# tracing when an OTLP endpoint is configured. One call; each layer degrades to a
# pass-through when its dependency is absent.
configure_tracer("nms-sim")
instrument_app(app, "nms-sim")


@app.get("/health")
async def health() -> dict:
    """Liveness probe. Backed by oss.outages; no in-memory fallback."""
    return {"status": "ok", "service": "nms-sim", "backing": "postgres-oss-outages"}


@app.get("/network-status")
def network_status(area: str = "", lang: str = "fr") -> dict:
    """Incidents actifs connus pour une zone.

    Voir incidents.get_network_status pour les quatre états possibles. Une liste vide
    n'implique PLUS « tout va bien » : seul status="operational" avec verified=true
    autorise cette conclusion.
    """
    with session_scope() as session:
        return incidents.get_network_status(session, area, lang)


@app.get("/geo-keyterms")
def geo_keyterms(lang: str = "fr", limit: int = 100) -> dict:
    """Noms de lieux attendus par la transcription vocale (source : base)."""
    scope = [
        code.strip()
        for code in os.getenv("STT_KEYTERM_SCOPE", "").split(",")
        if code.strip()
    ]
    with session_scope() as session:
        return {
            "language": lang,
            "keyterms": geo_resolver.keyterms(session, lang, limit, scope or None),
        }


def run() -> None:
    import uvicorn

    uvicorn.run(app, host=os.getenv("HOST", "0.0.0.0"), port=int(os.getenv("PORT", "8108")))


if __name__ == "__main__":
    run()
