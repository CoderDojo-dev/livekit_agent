"""Observability: correlation ids, Prometheus metrics, and OpenTelemetry tracing.

`instrument_app(app, "service-name")` is the one call a FastAPI service needs. It wires a
correlation id onto every request and log line (stdlib only, always on), Prometheus metrics and a
`/metrics` endpoint (whenever prometheus_client is installed), and OTel tracing (whenever an OTLP
endpoint is configured).
"""
from observability_kit.correlation import (
    CORRELATION_HEADER,
    CorrelationFilter,
    correlation_headers,
    current_correlation_id,
    install_log_correlation,
    new_correlation_id,
    set_correlation_id,
    show_correlation_in_logs,
)
from observability_kit.instrument import instrument_app, route_template
from observability_kit.metrics import (
    incr_action,
    incr_notification,
    incr_policy_verdict,
    metrics_available,
    render_metrics,
    serve_metrics,
)
from observability_kit.telemetry import (
    configure_tracer,
    extract_trace_context,
    get_tracer,
    incr_escalation,
    incr_fallback,
    inject_trace_context,
    record_ttfa,
    record_ttft,
    trace_requests,
    trace_span,
)

__all__ = [
    "CORRELATION_HEADER",
    "CorrelationFilter",
    "configure_tracer",
    "correlation_headers",
    "current_correlation_id",
    "extract_trace_context",
    "get_tracer",
    "incr_action",
    "incr_escalation",
    "incr_fallback",
    "incr_notification",
    "incr_policy_verdict",
    "inject_trace_context",
    "install_log_correlation",
    "instrument_app",
    "metrics_available",
    "new_correlation_id",
    "record_ttfa",
    "record_ttft",
    "render_metrics",
    "route_template",
    "serve_metrics",
    "set_correlation_id",
    "show_correlation_in_logs",
    "trace_requests",
    "trace_span",
]
