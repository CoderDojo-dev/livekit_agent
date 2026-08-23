"""OpenTelemetry tracer + meter + named instruments (Blueprint section 16).

Two design rules keep this safe to call from every service and the worker hot path:
  1. **Dependency-optional**: if the OTel SDK is not installed, everything degrades to a no-op.
  2. **Endpoint-gated**: telemetry is only wired when OTEL_EXPORTER_OTLP_ENDPOINT is set, so dev
     runs unchanged and nothing blocks on an absent collector.
Recording helpers never raise - metrics must never break a call.

WHAT CHANGED, AND WHY
---------------------
Rule 2 had a consequence nobody intended: with no collector there is no tracer provider, so
`inject_trace_context` wrote no header and every recording helper wrote to nowhere. The platform
ran with no correlation id and no metrics unless someone stood up OTLP.

Both are now unconditional, without weakening either rule:

  * every helper ALSO records to `observability_kit.metrics` (Prometheus, pull-based, no
    collector needed). OTel still receives it when an endpoint is set. No call site changed.
  * `inject_trace_context` ALSO carries `X-Correlation-ID` from `observability_kit.correlation`,
    which is stdlib-only and always present.
"""
from __future__ import annotations

import logging
import os
from contextlib import contextmanager, suppress
from typing import Any

from observability_kit import metrics as _prom
from observability_kit.correlation import correlation_headers

logger = logging.getLogger(__name__)

try:  # OTel SDK is optional
    from opentelemetry import metrics as _otel_metrics
    from opentelemetry import trace as _otel_trace
    from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
    from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    _OTEL_AVAILABLE = True
except Exception:
    _OTEL_AVAILABLE = False

_METRIC_PREFIX = "telecom.agent"
_instruments: dict[str, Any] = {}
_configured = False


def configure_tracer(service_name: str) -> None:
    """Wire the global tracer + meter for ``service_name`` if OTel is available and an endpoint is set."""
    global _configured
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    if not endpoint or not _OTEL_AVAILABLE:
        logger.info("OTel disabled (endpoint=%s sdk=%s) for %s", bool(endpoint), _OTEL_AVAILABLE, service_name)
        return
    if _configured:
        return

    resource = Resource.create({"service.name": service_name})
    tracer_provider = TracerProvider(resource=resource)
    tracer_provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
    _otel_trace.set_tracer_provider(tracer_provider)

    reader = PeriodicExportingMetricReader(OTLPMetricExporter(endpoint=endpoint))
    _otel_metrics.set_meter_provider(MeterProvider(resource=resource, metric_readers=[reader]))

    _build_instruments(service_name)
    _configured = True
    logger.info("OTel configured for %s -> %s", service_name, endpoint)


def _build_instruments(service_name: str) -> None:
    meter = _otel_metrics.get_meter(service_name)
    _instruments["ttfa"] = meter.create_histogram(
        f"{_METRIC_PREFIX}.ttfa.seconds", unit="s", description="Time to first audio"
    )
    _instruments["ttft"] = meter.create_histogram(
        f"{_METRIC_PREFIX}.ttft.seconds", unit="s", description="Time to first token (LLM)"
    )
    _instruments["fallback"] = meter.create_counter(
        f"{_METRIC_PREFIX}.fallback.activations", description="Provider fallback activations"
    )
    _instruments["escalation"] = meter.create_counter(
        f"{_METRIC_PREFIX}.escalations", description="Escalations to a manager/human"
    )


def record_ttfa(seconds: float, language: str | None = None) -> None:
    """Record a time-to-first-audio observation. Prometheus always; OTel when configured."""
    _prom.record_ttfa(seconds, language)
    histogram = _instruments.get("ttfa")
    if histogram is not None:
        with suppress(Exception):
            histogram.record(seconds, {"language": language or "unknown"})


def record_ttft(seconds: float, language: str | None = None) -> None:
    """Record a time-to-first-token observation. Prometheus always; OTel when configured."""
    _prom.record_ttft(seconds, language)
    histogram = _instruments.get("ttft")
    if histogram is not None:
        with suppress(Exception):
            histogram.record(seconds, {"language": language or "unknown"})


def incr_fallback(component: str) -> None:
    """Count a provider fallback activation for ``component`` (stt/llm/tts)."""
    _prom.incr_fallback(component)
    counter = _instruments.get("fallback")
    if counter is not None:
        with suppress(Exception):
            counter.add(1, {"component": component})


def incr_escalation(trigger: str) -> None:
    """Count an escalation, labelled by trigger."""
    _prom.incr_escalation(trigger)
    counter = _instruments.get("escalation")
    if counter is not None:
        with suppress(Exception):
            counter.add(1, {"trigger": trigger})


def get_tracer(service_name: str = "telecom.platform") -> object | None:
    """Return an OpenTelemetry tracer if available, or None."""
    if not _OTEL_AVAILABLE:
        return None
    with suppress(Exception):
        return _otel_trace.get_tracer(service_name)
    return None


def inject_trace_context(headers: dict[str, str] | None = None) -> dict[str, str]:
    """Add correlation + W3C tracecontext headers to ``headers`` for an outbound call.

    The correlation id goes on unconditionally - that is the point of it. `traceparent` is added
    on top when OTel is available AND a span is recording, which is the only situation in which
    it would carry a valid trace id.
    """
    carrier = correlation_headers(headers)
    if not _OTEL_AVAILABLE:
        return carrier
    with suppress(Exception):
        from opentelemetry.propagate import inject
        inject(carrier)
    return carrier


def extract_trace_context(headers: Any) -> Any | None:
    """Extract W3C tracecontext from HTTP headers (dict or FastAPI Request.headers). Safe no-op when OTel is absent."""
    if not _OTEL_AVAILABLE or headers is None:
        return None
    with suppress(Exception):
        from opentelemetry.propagate import extract
        return extract(headers)
    return None


@contextmanager
def trace_span(name: str, attributes: dict[str, Any] | None = None, headers: Any | None = None):
    """Context manager to start a span (and extract remote trace context if `headers` provided). Safe no-op when OTel absent."""
    if not _OTEL_AVAILABLE:
        yield None
        return
    try:
        tracer = _otel_trace.get_tracer("telecom.platform")
        ctx = extract_trace_context(headers) if headers is not None else None
        with tracer.start_as_current_span(name, attributes=attributes or {}, context=ctx) as span:
            yield span
    except Exception:
        yield None


def trace_requests(app: Any, service_name: str) -> None:
    """FastAPI/Starlette HTTP middleware to extract remote trace context and wrap requests in a span."""
    if not hasattr(app, "middleware"):
        return

    @app.middleware("http")
    async def _otel_trace_middleware(request: Any, call_next: Any) -> Any:
        if not _OTEL_AVAILABLE or not _configured:
            return await call_next(request)
        path = getattr(getattr(request, "url", None), "path", "")
        if path in {"/health", "/healthz", "/livez", "/readyz"}:
            return await call_next(request)
        headers = getattr(request, "headers", {})
        method = getattr(request, "method", "HTTP")
        with trace_span(f"{service_name}:{method} {path}", attributes={"http.method": method, "http.target": path}, headers=headers):
            return await call_next(request)
