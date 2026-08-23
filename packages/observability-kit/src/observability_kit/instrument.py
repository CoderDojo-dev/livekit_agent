"""One call to make a FastAPI service observable: `instrument_app(app, "name")`.

WHAT IT WIRES, AND WHY IN THAT ORDER
------------------------------------
Starlette runs middleware in reverse registration order, so the LAST one added is the outermost.
Registration here is deliberate:

    correlation  (outermost - everything below it, including the tracer and the handler's own
                  logging, must see the id)
      -> metrics (measures the handler AND the tracing overhead, which is what a caller waits for)
        -> tracing (OTel; a no-op unless an endpoint is configured)
          -> handler

Correlation has to be outermost because its whole purpose is that every line emitted while
handling the request carries the same id. A metrics or tracing layer above it would emit lines
without one.

WHY A ROUTE TEMPLATE AND NOT A PATH
-----------------------------------
The route label is `scope["route"].path_format` - `/api/v1/disputes/{reference}` - read AFTER the
router has matched. The resolved path would be one Prometheus time series per claim, per session,
per customer, forever. An unmatched request (404, a scanner) collapses to a single `<unmatched>`
bucket rather than minting a series for whatever it probed.
"""
from __future__ import annotations

import logging
import os
import time
from typing import Any

from observability_kit import metrics as _metrics
from observability_kit.correlation import (
    CORRELATION_HEADER,
    install_log_correlation,
    reset_correlation_id,
    resolve_correlation_id,
    set_correlation_id,
    show_correlation_in_logs,
)
from observability_kit.telemetry import trace_requests

logger = logging.getLogger(__name__)

#: Neither a caller's request nor worth a time series: probes and the scrape itself. Measuring
#: the scrape would make the metric that reports load also generate it.
DEFAULT_EXCLUDED = frozenset({"/health", "/healthz", "/livez", "/readyz", "/metrics"})

#: Single bucket for anything the router did not match, so a path scanner cannot mint series.
UNMATCHED_ROUTE = "<unmatched>"


def _log_format_enabled() -> bool:
    """Whether to splice the id into log formats. `LOG_CORRELATION_FORMAT=0` opts out.

    On by default because an id nobody can see is not traceability. Opt-out because a deployment
    shipping structured JSON logs to a collector wants to add the field its own way, and having
    a library edit its format string underneath it would be worse than unhelpful.
    """
    return os.getenv("LOG_CORRELATION_FORMAT", "1").strip().lower() not in {"0", "false", "no"}


def route_template(request: Any) -> str:
    """The matched route's template, or `<unmatched>`.

    `path_format` is FastAPI's own template; `path` is Starlette's equivalent on a plain route or
    a Mount. Both are bounded by the number of routes the service declares, which is the property
    that makes this safe to use as a label.
    """
    scope = getattr(request, "scope", None)
    route = scope.get("route") if isinstance(scope, dict) else None
    if route is None:
        return UNMATCHED_ROUTE
    template = getattr(route, "path_format", None) or getattr(route, "path", None)
    return template or UNMATCHED_ROUTE


def instrument_app(
    app: Any,
    service_name: str,
    *,
    metrics_path: str = "/metrics",
    excluded: frozenset[str] = DEFAULT_EXCLUDED,
) -> None:
    """Wire correlation, Prometheus metrics, an exposition endpoint, and OTel tracing.

    Safe to call on any FastAPI/Starlette app, and safe to call when neither OTel nor
    `prometheus_client` is installed: every layer degrades to a pass-through.
    """
    if not hasattr(app, "middleware"):
        logger.debug("instrument_app: %s is not a middleware-capable app", service_name)
        return

    install_log_correlation()
    # Make it visible now, for anything logged during import and startup. A SECOND pass happens
    # on the first request (see the correlation middleware): uvicorn installs its own handlers
    # after the app object is built, and without that pass every access line - the majority of
    # what a service logs - would carry the id on the record and never print it.
    format_logs = _log_format_enabled()
    if format_logs:
        show_correlation_in_logs()
    log_format_applied = not format_logs

    # --- innermost of the three: OTel tracing (already endpoint-gated) --------------------
    trace_requests(app, service_name)

    # --- middle: Prometheus ---------------------------------------------------------------
    @app.middleware("http")
    async def _metrics_middleware(request: Any, call_next: Any) -> Any:
        path = getattr(getattr(request, "url", None), "path", "")
        if path in excluded:
            return await call_next(request)

        started = time.perf_counter()
        status = 500  # a handler that raises still happened, and still took time
        try:
            response = await call_next(request)
            status = getattr(response, "status_code", 200)
            return response
        finally:
            # Read the template AFTER routing: the router populates scope["route"] on the way in,
            # and this runs on the way out.
            _metrics.observe_http(
                service_name,
                getattr(request, "method", "HTTP"),
                route_template(request),
                status,
                time.perf_counter() - started,
            )

    # --- outermost: correlation ------------------------------------------------------------
    #
    # WHERE THE ID REACHES, EXACTLY
    # -----------------------------
    # IN: the handler, every client it calls, every background task it schedules, and every log
    # line any of them emit. That is the whole application surface, and it is what "which log
    # lines belong to this call?" actually means.
    #
    # OUT: two lines the SERVER emits rather than the application.
    #
    #   * Starlette's ServerErrorMiddleware sits above all user middleware, so its traceback for
    #     an unhandled exception falls outside this binding. That is handled below: the exception
    #     is logged HERE first, with the id and the route, then re-raised for Starlette to turn
    #     into a 500. One concise line, no traceback (Starlette prints that one), and it is the
    #     join between "something failed" and everything else the request did.
    #
    #   * uvicorn's access line is emitted while the response body is SENT, which happens after
    #     this middleware has returned and the binding is gone. It prints "-".
    #
    # The binding is not simply left in place to cover it, because an HTTP/1.1 keep-alive
    # connection serves several requests from the same task: an un-reset contextvar would hand
    # request N's id to request N+1. A missing id on one line is a gap; a WRONG id on it is a
    # false trail through an incident, which is worse.
    #
    # Nothing is actually lost. The access line carries method, route, status and duration -
    # every one of which is already a Prometheus series recorded by the middleware below.
    @app.middleware("http")
    async def _correlation_middleware(request: Any, call_next: Any) -> Any:
        # One-shot, on the first request: by now uvicorn's handlers exist. A `startup` hook would
        # be the obvious place, but `@app.on_event` is deprecated and `lifespan` can only be
        # passed at construction - which `instrument_app` is called too late to do.
        nonlocal log_format_applied
        if not log_format_applied:
            log_format_applied = True
            show_correlation_in_logs()

        correlation_id = resolve_correlation_id(getattr(request, "headers", {}))
        token = set_correlation_id(correlation_id)
        try:
            response = await call_next(request)
            # Echoed so a caller can quote it in a bug report, and so a gateway can log it
            # against the same request without parsing a body.
            with_headers = getattr(response, "headers", None)
            if with_headers is not None:
                with_headers[CORRELATION_HEADER] = correlation_id
            return response
        except Exception as exc:
            logger.error(
                "unhandled exception in %s %s (%s): %s",
                getattr(request, "method", "HTTP"),
                route_template(request),
                service_name,
                exc,
            )
            raise
        finally:
            reset_correlation_id(token)

    _add_metrics_route(app, metrics_path)


def _add_metrics_route(app: Any, metrics_path: str) -> None:
    """Expose the Prometheus exposition, without pulling FastAPI into this package's imports."""
    try:
        from fastapi import Response
    except Exception:  # pragma: no cover - FastAPI absent (the worker, tests)
        logger.debug("fastapi not importable; %s not exposed", metrics_path)
        return

    @app.get(metrics_path, include_in_schema=False)
    def _metrics_endpoint() -> Response:
        """Prometheus exposition. Excluded from the OpenAPI schema: it is not part of the API."""
        payload, content_type = _metrics.render_metrics()
        return Response(content=payload, media_type=content_type)
