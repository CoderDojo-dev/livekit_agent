"""Correlation id that works with OpenTelemetry, and without it.

THE PROBLEM THIS SOLVES
-----------------------
Traceability was W3C `traceparent` and nothing else, injected by `inject_trace_context`. That
call is gated on the OTel SDK being importable AND a tracer provider being configured, which
only happens when `OTEL_EXPORTER_OTLP_ENDPOINT` is set. Without a collector there is no active
span, `inject()` writes no header, and the platform runs with **no correlation id at all** - so
"which log lines belong to this call?" had no answer in the default deployment.

An id you only get when a collector is running is not traceability. This module gives every
request one, from the standard library alone.

ONE ID, TWO REPRESENTATIONS
---------------------------
When a `traceparent` IS present, the correlation id is taken FROM it - its 32-hex trace-id -
rather than invented alongside it. So a log line and a span carry the same value and join without
a lookup table, and turning OTel on later changes nothing about the ids already in the logs.
When there is no traceparent, a fresh 32-hex id is minted in the same shape.

WHY A CONTEXTVAR
----------------
`contextvars` follow async tasks the way thread-locals follow threads, so a handler, the client
call it makes, and the log lines both emit all see the same id without threading a parameter
through every signature. A background task started with `asyncio.create_task` inherits the
context at creation, which is what makes the fire-and-forget notification path carry the id of
the request that scheduled it.
"""
from __future__ import annotations

import logging
import secrets
from contextlib import suppress
from contextvars import ContextVar, Token

#: Inbound and outbound header. `X-Request-ID` is accepted as an alias because gateways,
#: load balancers and curl users all reach for it, and refusing a caller's own id would break
#: the chain at our door.
CORRELATION_HEADER = "X-Correlation-ID"
_ACCEPTED_HEADERS = (CORRELATION_HEADER, "X-Request-ID")

#: W3C traceparent: version "-" trace-id(32 hex) "-" span-id(16 hex) "-" flags.
_TRACEPARENT_HEADER = "traceparent"
_TRACE_ID_HEX = 32

#: A trace-id of all zeros is the W3C "invalid" value; deriving a correlation id from it would
#: give every request the same one.
_INVALID_TRACE_ID = "0" * _TRACE_ID_HEX

_correlation_id: ContextVar[str | None] = ContextVar("correlation_id", default=None)


def new_correlation_id() -> str:
    """Mint a fresh id, in the same 32-hex shape a W3C trace-id uses."""
    return secrets.token_hex(16)


def current_correlation_id() -> str | None:
    """The id bound to the current context, or None outside a request."""
    return _correlation_id.get()


def set_correlation_id(value: str | None) -> Token:
    """Bind ``value`` to the current context. Returns a token for `reset_correlation_id`."""
    return _correlation_id.set(value or None)


def reset_correlation_id(token: Token) -> None:
    """Unbind, restoring whatever was bound before. Never raises."""
    # The token can belong to a different context (the middleware finished in another task).
    # Losing the reset is harmless: the context itself is discarded with the request.
    with suppress(ValueError):
        _correlation_id.reset(token)


def _normalise(value: str | None) -> str | None:
    """Accept a caller-supplied id, within limits.

    Bounded and character-restricted because this value reaches log lines, response headers and
    metric-adjacent code paths. An unbounded header is a log-injection vector and an unbounded
    label is a cardinality one; neither is worth the convenience of echoing arbitrary input.
    """
    if not value:
        return None
    candidate = value.strip()[:128]
    if not candidate:
        return None
    if not all(char.isalnum() or char in "-_." for char in candidate):
        return None
    return candidate


def trace_id_from_traceparent(traceparent: str | None) -> str | None:
    """The trace-id inside a W3C traceparent header, or None if absent/malformed/invalid."""
    if not traceparent:
        return None
    parts = traceparent.strip().split("-")
    if len(parts) < 3:
        return None
    trace_id = parts[1].lower()
    if len(trace_id) != _TRACE_ID_HEX or trace_id == _INVALID_TRACE_ID:
        return None
    try:
        int(trace_id, 16)
    except ValueError:
        return None
    return trace_id


def resolve_correlation_id(headers: object) -> str:
    """The id for an inbound request: the caller's, else the traceparent's, else a fresh one.

    Order matters. An explicit `X-Correlation-ID` is a deliberate choice by the caller and wins;
    a traceparent is the next best because it means the two systems agree; minting is the
    fallback that guarantees there is always an id.
    """
    get = getattr(headers, "get", None)
    if callable(get):
        for name in _ACCEPTED_HEADERS:
            supplied = _normalise(get(name) or get(name.lower()))
            if supplied:
                return supplied
        derived = trace_id_from_traceparent(get(_TRACEPARENT_HEADER))
        if derived:
            return derived
    return new_correlation_id()


def correlation_headers(headers: dict[str, str] | None = None) -> dict[str, str]:
    """Add the current correlation id to ``headers`` for an outbound call.

    Nothing is added outside a request context: a fabricated id on a startup probe or a cron job
    would look like a request that never happened.
    """
    carrier = dict(headers or {})
    value = current_correlation_id()
    if value:
        carrier.setdefault(CORRELATION_HEADER, value)
    return carrier


class CorrelationFilter(logging.Filter):
    """Puts `correlation_id` on a record. Kept for anyone who wants the filter form explicitly.

    `install_log_correlation` does NOT use this - see the note there for why a filter is the wrong
    mechanism for blanket coverage.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "correlation_id"):
            record.correlation_id = current_correlation_id() or "-"
        return True


_FACTORY_MARKER = "_observability_kit_correlation"


def install_log_correlation(logger_name: str | None = None) -> None:
    """Make every log record carry `correlation_id`, whoever emitted it.

    WHY A RECORD FACTORY AND NOT A FILTER
    -------------------------------------
    A filter on a LOGGER only runs for records that logger creates: a record propagated up from a
    child goes straight to the ancestor's HANDLERS, and `Logger.filter` is never consulted. So a
    filter on root misses everything from `uvicorn.error`, `httpx`, SQLAlchemy - which is most of
    what you want correlated.

    A filter on a HANDLER does cover propagated records, but only handlers that already exist.
    Uvicorn installs its own during startup, a service may reconfigure logging afterwards, and
    every one added after this call would be uncorrelated.

    `logging.setLogRecordFactory` sits where records are BORN, before any logger, handler or
    filter. One hook, total coverage, no ordering requirement.

    Idempotent: the wrapper is marked, so calling this from several services in one process (or
    twice in one) does not build a chain of wrappers.

    ``logger_name`` is accepted for backward compatibility and ignored - the factory is global by
    nature, which is the point.
    """
    del logger_name  # the factory covers every logger; naming one would be misleading

    existing = logging.getLogRecordFactory()
    if getattr(existing, _FACTORY_MARKER, False):
        return

    def factory(*args: object, **kwargs: object) -> logging.LogRecord:
        record = existing(*args, **kwargs)
        record.correlation_id = current_correlation_id() or "-"
        return record

    setattr(factory, _FACTORY_MARKER, True)
    logging.setLogRecordFactory(factory)


#: Where the id is spliced into an existing format string. Prefix rather than suffix: a truncated
#: log line keeps the id, and grep-by-id works on the start of the line.
_FORMAT_TOKEN = "[%(correlation_id)s]"

#: Used only when a handler has no formatter of its own to extend.
_DEFAULT_FORMAT = "%(levelname)s %(name)s [%(correlation_id)s] %(message)s"

#: Loggers whose handlers uvicorn installs at startup, after the app is built.
_SERVER_LOGGERS = ("", "uvicorn", "uvicorn.error", "uvicorn.access")


def show_correlation_in_logs(logger_names: tuple[str, ...] = _SERVER_LOGGERS) -> None:
    """Make the id VISIBLE, by splicing it into the template each handler already uses.

    `install_log_correlation` puts `correlation_id` on every record. Nothing prints it: uvicorn's
    default format does not mention the field, so the attribute is there and the operator cannot
    see it - which is the same as not having it.

    WHY THE TEMPLATE IS MUTATED IN PLACE
    ------------------------------------
    The obvious implementation - build a `logging.Formatter` with the old format string plus the
    id - breaks uvicorn. Its handlers carry `DefaultFormatter` and `AccessFormatter`, SUBCLASSES
    that fill in fields the base class knows nothing about (`levelprefix`, `client_addr`,
    `request_line`, `status_code`) during their own `formatMessage`. Swapping in a plain
    Formatter keeps the template and loses the code that populates it, and every access line then
    dies with `KeyError: 'levelprefix'`.

    So the formatter INSTANCE is kept, exactly as its owner configured it, and only its template
    string changes. Colour handling, field injection and any custom behaviour survive untouched.

    Idempotent, and conservative: a handler whose template already mentions `correlation_id` is
    skipped, and a formatter whose internals do not look as expected is left alone rather than
    guessed at. Making logs unreadable would be a far worse outcome than an invisible id.
    """
    for name in logger_names:
        for handler in logging.getLogger(name).handlers:
            _splice(handler)


def _splice(handler: logging.Handler) -> None:
    """Prefix the correlation token onto one handler's template. Never raises."""
    formatter = handler.formatter
    if formatter is None:
        handler.setFormatter(logging.Formatter(_DEFAULT_FORMAT))
        return

    style = getattr(formatter, "_style", None)
    template = getattr(style, "_fmt", None)
    if not isinstance(template, str) or "correlation_id" in template:
        return
    # Only %-style templates can take this token; a {}- or $-style one would need a different
    # placeholder, and quietly inserting the wrong one prints a literal in every log line.
    #
    # An exact type check, not isinstance: StrFormatStyle and StringTemplateStyle both SUBCLASS
    # PercentStyle in the standard library, so isinstance would happily accept a "{message}"
    # template and corrupt it.
    if type(style) is not logging.PercentStyle:
        return

    updated = f"{_FORMAT_TOKEN} {template}"
    try:
        style._fmt = updated
        # `Formatter._fmt` is a stale copy on some versions; keep the two in step so anything
        # reading either sees the same template.
        if getattr(formatter, "_fmt", None) is not None:
            formatter._fmt = updated
    except Exception:  # pragma: no cover - a formatter that refuses mutation keeps its own format
        return
