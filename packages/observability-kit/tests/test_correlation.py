"""Offline tests for the correlation id (stdlib only - no OTel, no FastAPI, no network).

The properties asserted here are the ones that make the id trustworthy: there is ALWAYS one, it
agrees with the trace id when there is a trace, it never echoes unbounded caller input, and it
does not leak between concurrent requests.
"""
from __future__ import annotations

import asyncio
import io
import logging

import pytest

from observability_kit.correlation import (
    CORRELATION_HEADER,
    CorrelationFilter,
    correlation_headers,
    current_correlation_id,
    install_log_correlation,
    new_correlation_id,
    reset_correlation_id,
    resolve_correlation_id,
    set_correlation_id,
    show_correlation_in_logs,
    trace_id_from_traceparent,
)

VALID_TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"
VALID_TRACEPARENT = f"00-{VALID_TRACE_ID}-00f067aa0ba902b7-01"


@pytest.fixture(autouse=True)
def _clean_context():
    token = set_correlation_id(None)
    yield
    reset_correlation_id(token)


# --- minting ---------------------------------------------------------------------------------
def test_a_minted_id_has_the_shape_of_a_trace_id() -> None:
    # Same 32-hex shape as a W3C trace-id, so a log line looks the same whether OTel is on or off.
    value = new_correlation_id()
    assert len(value) == 32
    int(value, 16)


def test_minted_ids_are_unique() -> None:
    assert len({new_correlation_id() for _ in range(100)}) == 100


# --- resolution order ------------------------------------------------------------------------
def test_an_explicit_caller_id_wins() -> None:
    headers = {CORRELATION_HEADER: "caller-chosen-id", "traceparent": VALID_TRACEPARENT}
    assert resolve_correlation_id(headers) == "caller-chosen-id"


def test_x_request_id_is_accepted_as_an_alias() -> None:
    # Gateways and curl users reach for this one; refusing it would break the chain at our door.
    assert resolve_correlation_id({"X-Request-ID": "from-the-gateway"}) == "from-the-gateway"


def test_the_trace_id_is_used_when_there_is_no_explicit_id() -> None:
    # The property that makes logs and spans join without a lookup table.
    assert resolve_correlation_id({"traceparent": VALID_TRACEPARENT}) == VALID_TRACE_ID


def test_an_id_is_minted_when_there_is_nothing_to_derive_from() -> None:
    value = resolve_correlation_id({})
    assert len(value) == 32


def test_resolution_survives_headers_without_a_get() -> None:
    assert len(resolve_correlation_id(None)) == 32
    assert len(resolve_correlation_id(object())) == 32


# --- what a caller may put in it -------------------------------------------------------------
def test_an_over_long_caller_id_is_truncated_not_echoed() -> None:
    # This value reaches log lines and a response header; unbounded input is a log-injection vector.
    resolved = resolve_correlation_id({CORRELATION_HEADER: "a" * 500})
    assert len(resolved) == 128


def test_a_caller_id_with_control_characters_is_rejected() -> None:
    # Rejected, then minted: there is still an id, it is just ours.
    resolved = resolve_correlation_id({CORRELATION_HEADER: "abc\ninjected: line"})
    assert "\n" not in resolved
    assert len(resolved) == 32


def test_a_blank_caller_id_falls_through() -> None:
    assert resolve_correlation_id({CORRELATION_HEADER: "   "}) != "   "


def test_safe_punctuation_is_preserved() -> None:
    assert resolve_correlation_id({CORRELATION_HEADER: "req-2026.08_23"}) == "req-2026.08_23"


# --- traceparent parsing ---------------------------------------------------------------------
def test_traceparent_parsing_accepts_a_valid_header() -> None:
    assert trace_id_from_traceparent(VALID_TRACEPARENT) == VALID_TRACE_ID


@pytest.mark.parametrize(
    "header",
    [
        None,
        "",
        "garbage",
        "00-tooshort-00f067aa0ba902b7-01",
        "00-" + "z" * 32 + "-00f067aa0ba902b7-01",
        # All-zero trace id is the W3C "invalid" value: deriving from it would give every
        # request in the fleet the same correlation id.
        "00-" + "0" * 32 + "-00f067aa0ba902b7-01",
    ],
)
def test_traceparent_parsing_rejects_everything_else(header) -> None:
    assert trace_id_from_traceparent(header) is None


# --- context binding -------------------------------------------------------------------------
def test_nothing_is_bound_outside_a_request() -> None:
    assert current_correlation_id() is None


def test_binding_and_resetting() -> None:
    token = set_correlation_id("bound")
    assert current_correlation_id() == "bound"
    reset_correlation_id(token)
    assert current_correlation_id() is None


def test_resetting_a_foreign_token_does_not_raise() -> None:
    # The middleware can finish in a different task than it started in; losing the reset is
    # harmless because the context is discarded with the request.
    async def make_token():
        return set_correlation_id("from-another-task")

    token = asyncio.run(make_token())
    reset_correlation_id(token)  # must not raise


def test_concurrent_requests_do_not_see_each_other_s_id() -> None:
    """The whole reason this is a contextvar rather than a module global."""
    seen: dict[str, str | None] = {}

    async def handler(name: str, delay: float) -> None:
        token = set_correlation_id(name)
        await asyncio.sleep(delay)
        seen[name] = current_correlation_id()
        reset_correlation_id(token)

    async def main() -> None:
        await asyncio.gather(handler("first", 0.02), handler("second", 0.01))

    asyncio.run(main())
    assert seen == {"first": "first", "second": "second"}


def test_a_background_task_inherits_the_id_that_scheduled_it() -> None:
    """What makes a fire-and-forget notification carry the id of its request."""
    captured: list[str | None] = []

    async def main() -> None:
        set_correlation_id("scheduling-request")
        task = asyncio.create_task(_capture(captured))
        await task

    asyncio.run(main())
    assert captured == ["scheduling-request"]


async def _capture(sink: list[str | None]) -> None:
    sink.append(current_correlation_id())


# --- outbound --------------------------------------------------------------------------------
def test_outbound_headers_carry_the_id() -> None:
    set_correlation_id("outbound-id")
    assert correlation_headers()[CORRELATION_HEADER] == "outbound-id"


def test_outbound_headers_preserve_what_the_caller_passed() -> None:
    set_correlation_id("outbound-id")
    carrier = correlation_headers({"X-API-Key": "secret"})
    assert carrier["X-API-Key"] == "secret"


def test_outbound_headers_never_overwrite_an_explicit_id() -> None:
    set_correlation_id("ours")
    carrier = correlation_headers({CORRELATION_HEADER: "theirs"})
    assert carrier[CORRELATION_HEADER] == "theirs"


def test_nothing_is_added_outside_a_request() -> None:
    # A fabricated id on a startup probe would look like a request that never happened.
    assert correlation_headers() == {}


# --- logging ---------------------------------------------------------------------------------
def test_the_filter_puts_the_id_on_every_record() -> None:
    record = logging.LogRecord("t", logging.INFO, __file__, 1, "msg", None, None)
    set_correlation_id("log-id")
    assert CorrelationFilter().filter(record) is True
    assert record.correlation_id == "log-id"


def test_records_outside_a_request_get_a_dash_not_a_blank() -> None:
    # A blank field is ambiguous about whether the id is missing or empty.
    record = logging.LogRecord("t", logging.INFO, __file__, 1, "msg", None, None)
    CorrelationFilter().filter(record)
    assert record.correlation_id == "-"


def test_installing_log_correlation_is_idempotent() -> None:
    # The wrapper is marked, so several services in one process (or two calls in one) do not
    # build a chain of factories.
    install_log_correlation()
    first = logging.getLogRecordFactory()
    install_log_correlation()
    assert logging.getLogRecordFactory() is first


def test_the_factory_reaches_a_logger_that_was_never_touched() -> None:
    """The reason this is a record factory and not a filter.

    A filter on root never runs for a record propagated up from a child logger, so every line
    from uvicorn, httpx and SQLAlchemy would be uncorrelated.
    """
    install_log_correlation()
    set_correlation_id("factory-id")
    record = logging.getLogger("some.third.party.library").makeRecord(
        "some.third.party.library", logging.INFO, __file__, 1, "msg", None, None
    )
    assert record.correlation_id == "factory-id"


def test_the_factory_chains_to_whatever_was_installed_before() -> None:
    marker = {}

    def previous(*args, **kwargs):
        record = logging.LogRecord(*args, **kwargs)
        record.from_previous_factory = True
        return record

    original = logging.getLogRecordFactory()
    logging.setLogRecordFactory(previous)
    try:
        # Force a fresh install over the custom factory.
        import observability_kit.correlation as correlation_module

        delattr_target = logging.getLogRecordFactory()
        assert not getattr(delattr_target, correlation_module._FACTORY_MARKER, False)
        install_log_correlation()
        record = logging.getLogger("chained").makeRecord(
            "chained", logging.INFO, __file__, 1, "msg", None, None
        )
        marker["chained"] = getattr(record, "from_previous_factory", False)
        marker["correlated"] = hasattr(record, "correlation_id")
    finally:
        logging.setLogRecordFactory(original)

    assert marker == {"chained": True, "correlated": True}


# --- making it visible -------------------------------------------------------------------------
def _handler_with_format(fmt: str | None) -> tuple[logging.Logger, logging.Handler]:
    logger = logging.getLogger(f"observability_kit.test.fmt.{fmt!r}")
    logger.handlers = []
    handler = logging.StreamHandler(io.StringIO())
    if fmt is not None:
        handler.setFormatter(logging.Formatter(fmt))
    logger.addHandler(handler)
    logger.propagate = False
    return logger, handler


def test_the_id_is_spliced_into_an_existing_format_not_replacing_it() -> None:
    # A deployment's timestamps, level and layout must survive; only the id is added.
    logger, handler = _handler_with_format("%(levelname)s %(name)s: %(message)s")
    show_correlation_in_logs((logger.name,))
    fmt = handler.formatter._style._fmt
    assert "%(correlation_id)s" in fmt
    assert "%(levelname)s %(name)s: %(message)s" in fmt


def test_a_handler_without_a_formatter_gets_a_usable_default() -> None:
    logger, handler = _handler_with_format(None)
    show_correlation_in_logs((logger.name,))
    assert "%(correlation_id)s" in handler.formatter._style._fmt


def test_splicing_is_idempotent() -> None:
    # Called at import AND on the first request; it must not stack prefixes.
    logger, handler = _handler_with_format("%(message)s")
    show_correlation_in_logs((logger.name,))
    once = handler.formatter._style._fmt
    show_correlation_in_logs((logger.name,))
    assert handler.formatter._style._fmt == once


def test_a_format_that_already_mentions_the_id_is_left_alone() -> None:
    original = "%(correlation_id)s | %(message)s"
    logger, handler = _handler_with_format(original)
    show_correlation_in_logs((logger.name,))
    assert handler.formatter._style._fmt == original


def test_the_rendered_line_actually_contains_the_id() -> None:
    logger, handler = _handler_with_format("%(levelname)s %(message)s")
    show_correlation_in_logs((logger.name,))
    install_log_correlation()
    set_correlation_id("visible-id")
    logger.warning("something happened")
    assert "visible-id" in handler.stream.getvalue()


class _UvicornLikeFormatter(logging.Formatter):
    """Stands in for uvicorn's DefaultFormatter/AccessFormatter.

    The essential property: the template names a field the base Formatter cannot supply, and the
    SUBCLASS fills it in. Replacing the instance with a plain Formatter keeps the template and
    loses the code behind it, which is how every access line ends up raising KeyError.
    """

    def formatMessage(self, record: logging.LogRecord) -> str:
        record.levelprefix = f"{record.levelname}:"
        return super().formatMessage(record)


def test_a_subclassed_formatter_keeps_working_after_splicing() -> None:
    """Regression: this is the failure that only a running uvicorn showed.

    Building a new logging.Formatter from the old format string produced
    `KeyError: 'levelprefix'` on every request.
    """
    logger = logging.getLogger("observability_kit.test.uvicorn_like")
    logger.handlers = []
    logger.propagate = False
    handler = logging.StreamHandler(io.StringIO())
    handler.setFormatter(_UvicornLikeFormatter("%(levelprefix)s %(message)s"))
    logger.addHandler(handler)

    show_correlation_in_logs((logger.name,))
    install_log_correlation()
    set_correlation_id("subclass-id")
    logger.warning("access line")

    written = handler.stream.getvalue()
    assert "subclass-id" in written        # the id is visible
    assert "WARNING:" in written           # and the subclass still filled its own field
    assert isinstance(handler.formatter, _UvicornLikeFormatter)  # instance preserved


def test_a_brace_style_formatter_is_left_alone() -> None:
    # A %-style token in a {}-style template would print literally in every line. Leaving the
    # format untouched is the lesser harm.
    logger = logging.getLogger("observability_kit.test.brace")
    logger.handlers = []
    logger.propagate = False
    handler = logging.StreamHandler(io.StringIO())
    handler.setFormatter(logging.Formatter("{levelname} {message}", style="{"))
    logger.addHandler(handler)

    show_correlation_in_logs((logger.name,))
    assert "correlation_id" not in handler.formatter._style._fmt

    set_correlation_id("brace-id")
    logger.warning("still readable")
    assert "still readable" in handler.stream.getvalue()
