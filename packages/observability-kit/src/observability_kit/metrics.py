"""Prometheus metrics: what the platform can be asked about, in numbers.

WHY PROMETHEUS AND NOT ONLY OTEL
--------------------------------
The OTel instruments in `telemetry` export over OTLP, which needs a collector. Nothing scrapes
them in a default deployment, so `record_ttfa` has been writing to nowhere. Prometheus pulls, so
a service that exposes `/metrics` is observable the moment Prometheus can reach it - no
collector, no exporter configuration, nothing to fail silently.

The two are not alternatives here. Every recording helper writes to BOTH: OTel when an endpoint
is configured, Prometheus always. No call site changes, and turning OTLP on later adds traces
without moving the metrics.

CARDINALITY IS THE WHOLE GAME
-----------------------------
A Prometheus label set is a time series. `route="/api/v1/disputes/{reference}"` is one series;
`route="/api/v1/disputes/REC-2026-000078"` is one series PER CLAIM, forever, and a handful of
UUID-bearing paths is how a metrics backend falls over. Every label below is bounded by
construction: route templates come from the router, statuses and verdicts come from CHECK
constraints, action types come from an allowlist. `_bounded` is the backstop for anything that
reaches a label from outside those.

DEPENDENCY-OPTIONAL, like the rest of this package: absent `prometheus_client`, every helper is
a no-op and `/metrics` reports that it is unavailable rather than 500ing.
"""
from __future__ import annotations

import logging
from contextlib import suppress
from typing import Any

logger = logging.getLogger(__name__)

try:
    from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Histogram
    from prometheus_client import generate_latest as _generate_latest

    _PROM_AVAILABLE = True
except Exception:  # pragma: no cover - exercised only where the lib is absent
    _PROM_AVAILABLE = False
    CONTENT_TYPE_LATEST = "text/plain; version=0.0.4; charset=utf-8"

#: Our own registry rather than the global default. The default collects process and GC metrics
#: from whatever else imported prometheus_client, which makes one service's `/metrics` depend on
#: its import graph. An explicit registry makes the exposition exactly what this module declares.
REGISTRY: Any = CollectorRegistry() if _PROM_AVAILABLE else None

_PREFIX = "telecom"

#: HTTP latency. Tight at the bottom because most of these are DB reads measured in milliseconds,
#: and a bucket boundary above the whole distribution tells you nothing.
_HTTP_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)

#: Voice latency (CDC section 10, "temps de réponse raisonnable pour interaction vocale"). A
#: caller hears a gap well before a second, so the resolution that matters is between 0.1 and 2s;
#: above 5s the call is already lost and one bucket is enough to say so.
_VOICE_BUCKETS = (0.1, 0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 5.0, 10.0)

#: A label value longer than this is not a bounded vocabulary, whatever it claims to be.
_MAX_LABEL = 64

_metrics: dict[str, Any] = {}


def _bounded(value: Any, fallback: str = "unknown") -> str:
    """Coerce a label to a short, printable string. The backstop against a cardinality bomb."""
    if value is None:
        return fallback
    text = str(value).strip()
    if not text:
        return fallback
    return text[:_MAX_LABEL]


def _build() -> None:
    """Declare the instruments once. Safe to call twice; a re-declaration is ignored."""
    if not _PROM_AVAILABLE or _metrics:
        return
    try:
        _metrics["http_requests"] = Counter(
            f"{_PREFIX}_http_requests_total",
            "HTTP requests handled, by route template and outcome.",
            ("service", "method", "route", "status"),
            registry=REGISTRY,
        )
        _metrics["http_duration"] = Histogram(
            f"{_PREFIX}_http_request_duration_seconds",
            "HTTP request latency, by route template.",
            ("service", "method", "route"),
            buckets=_HTTP_BUCKETS,
            registry=REGISTRY,
        )
        # --- the safety core, in numbers -------------------------------------------------
        # The single most important series on the platform: what policy decided, and on which
        # rule. A shift in the refused/escalate share is the first sign that a threshold, a
        # catalogue or an upstream is wrong.
        _metrics["policy_verdicts"] = Counter(
            f"{_PREFIX}_policy_verdicts_total",
            "Policy verdicts issued, by action, verdict and the rule that produced it.",
            ("action", "verdict", "rule"),
            registry=REGISTRY,
        )
        _metrics["actions"] = Counter(
            f"{_PREFIX}_actions_total",
            "Actions dispatched by the execution service, by type and outcome.",
            ("action", "status"),
            registry=REGISTRY,
        )
        _metrics["escalations"] = Counter(
            f"{_PREFIX}_escalations_total",
            "Escalations to a manager agent or a human, by trigger.",
            ("trigger",),
            registry=REGISTRY,
        )
        _metrics["fallbacks"] = Counter(
            f"{_PREFIX}_provider_fallbacks_total",
            "Provider fallback activations, by component (stt/llm/tts/webrtc).",
            ("component",),
            registry=REGISTRY,
        )
        _metrics["notifications"] = Counter(
            f"{_PREFIX}_notifications_total",
            "Outbound customer notifications, by channel and outcome.",
            ("channel", "status"),
            registry=REGISTRY,
        )
        # --- voice latency ---------------------------------------------------------------
        _metrics["ttfa"] = Histogram(
            f"{_PREFIX}_voice_ttfa_seconds",
            "Time to first audio: silence the caller actually hears.",
            ("language",),
            buckets=_VOICE_BUCKETS,
            registry=REGISTRY,
        )
        _metrics["ttft"] = Histogram(
            f"{_PREFIX}_voice_ttft_seconds",
            "Time to first token from the LLM.",
            ("language",),
            buckets=_VOICE_BUCKETS,
            registry=REGISTRY,
        )
    except ValueError as exc:
        # Duplicated timeseries: the module was imported twice under different names (a test
        # re-import, a reload). The first declaration is the live one; keep it.
        logger.debug("prometheus instruments already declared: %s", exc)


_build()


def observe_http(service: str, method: str, route: str, status: int, seconds: float) -> None:
    """Record one handled HTTP request. Never raises."""
    if not _metrics:
        return
    with suppress(Exception):
        labels = (_bounded(service), _bounded(method), _bounded(route))
        _metrics["http_requests"].labels(*labels, _bounded(status)).inc()
        _metrics["http_duration"].labels(*labels).observe(seconds)


def incr_policy_verdict(action: str, verdict: str, rule: str) -> None:
    """Count a policy verdict. Called by the policy service after it persists one."""
    if not _metrics:
        return
    with suppress(Exception):
        _metrics["policy_verdicts"].labels(
            _bounded(action), _bounded(verdict), _bounded(rule)
        ).inc()


def incr_action(action: str, status: str) -> None:
    """Count an execution outcome (executed / replayed / failed)."""
    if not _metrics:
        return
    with suppress(Exception):
        _metrics["actions"].labels(_bounded(action), _bounded(status)).inc()


def incr_notification(channel: str, status: str) -> None:
    """Count an outbound notification, sent or failed."""
    if not _metrics:
        return
    with suppress(Exception):
        _metrics["notifications"].labels(_bounded(channel), _bounded(status)).inc()


def incr_escalation(trigger: str) -> None:
    """Count an escalation. Mirrors the OTel counter of the same name."""
    if not _metrics:
        return
    with suppress(Exception):
        _metrics["escalations"].labels(_bounded(trigger)).inc()


def incr_fallback(component: str) -> None:
    """Count a provider fallback. Mirrors the OTel counter of the same name."""
    if not _metrics:
        return
    with suppress(Exception):
        _metrics["fallbacks"].labels(_bounded(component)).inc()


def record_ttfa(seconds: float, language: str | None = None) -> None:
    """Record time-to-first-audio. Mirrors the OTel histogram."""
    if not _metrics:
        return
    with suppress(Exception):
        _metrics["ttfa"].labels(_bounded(language, "unknown")).observe(seconds)


def record_ttft(seconds: float, language: str | None = None) -> None:
    """Record time-to-first-token. Mirrors the OTel histogram."""
    if not _metrics:
        return
    with suppress(Exception):
        _metrics["ttft"].labels(_bounded(language, "unknown")).observe(seconds)


def metrics_available() -> bool:
    """Whether an exposition can be rendered at all."""
    return bool(_metrics)


def render_metrics() -> tuple[bytes, str]:
    """The Prometheus exposition and its content type.

    Returns a readable comment rather than raising when the library is absent, so a scrape gets a
    200 with nothing in it instead of an alert about a service that is perfectly healthy.
    """
    if not _metrics:
        return b"# prometheus_client is not installed; no metrics exposed\n", CONTENT_TYPE_LATEST
    try:
        return _generate_latest(REGISTRY), CONTENT_TYPE_LATEST
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("metrics rendering failed: %s", exc)
        return b"# metrics rendering failed\n", CONTENT_TYPE_LATEST


#: Guard so a process that calls `serve_metrics` twice does not try to bind twice.
_exposition_port: int | None = None


def serve_metrics(port: int, addr: str = "0.0.0.0") -> bool:
    """Expose `/metrics` from a process that has no HTTP server of its own.

    `instrument_app` covers the eleven FastAPI services. The agent worker is not one of them: it
    is a LiveKit job runner with no ASGI app, so the four instruments only IT records - voice
    TTFA and TTFT, provider fallbacks, escalations - were written to a registry nothing could
    ever scrape. Declared, recorded, and unreachable.

    `prometheus_client.start_http_server` exists for exactly this: a daemon thread serving the
    exposition and nothing else. It is a thread rather than an async task on purpose - the worker's
    event loop belongs to the call, and a scrape must never contend with audio.

    Returns whether an exposition is now being served, and never raises: a metrics endpoint that
    fails to bind must not stop a worker from answering the phone.
    """
    global _exposition_port
    if not _PROM_AVAILABLE:
        logger.info("prometheus_client absent; no metrics exposition on port %s", port)
        return False
    if _exposition_port is not None:
        return _exposition_port == port

    try:
        from prometheus_client import start_http_server

        start_http_server(port, addr=addr, registry=REGISTRY)
    except Exception as exc:
        logger.warning("could not serve metrics on %s:%s: %s", addr, port, exc)
        return False

    _exposition_port = port
    logger.info("metrics exposition serving on %s:%s/metrics", addr, port)
    return True
