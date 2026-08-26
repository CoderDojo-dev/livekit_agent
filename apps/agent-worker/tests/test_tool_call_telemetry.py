"""Tool-call telemetry: what gets recorded, and what must never be counted wrong.

The console draws conclusions from these rows — "the ticketing tool is failing",
"this persona never uses knowledge_search" — so the failure that matters is not a
crash, it is a plausible number that is not true. These tests pin the three ways
this could quietly lie: mis-attributing the persona, counting a normal handoff as
a failure, and inventing a duration the SDK never reported.
"""
from __future__ import annotations

from types import SimpleNamespace

from observability.metrics_hook import attach_metrics


class BillingAgent:
    pass


class TriageAgent:
    pass


class FakeWriter:
    def __init__(self) -> None:
        self.tool_calls: list[dict] = []

    def record_llm_usage(self, **_kwargs) -> None:  # unused here, required by the hook
        pass

    def record_tool_call(self, *, agent, tool_name, succeeded, duration_ms) -> None:
        self.tool_calls.append(
            {
                "agent": agent,
                "tool_name": tool_name,
                "succeeded": succeeded,
                "duration_ms": duration_ms,
            }
        )


class FakeSession:
    """Captures the handlers attach_metrics registers so a test can fire them."""

    def __init__(self, current_agent=None, *, raise_on_agent: bool = False) -> None:
        self.handlers: dict[str, list] = {}
        self._current_agent = current_agent
        self._raise_on_agent = raise_on_agent

    @property
    def current_agent(self):
        if self._raise_on_agent:
            raise RuntimeError("no active agent")
        return self._current_agent

    def on(self, event: str):
        def register(fn):
            self.handlers.setdefault(event, []).append(fn)
            return fn

        return register

    def fire(self, event: str, payload) -> None:
        for handler in self.handlers.get(event, []):
            handler(payload)


def _call(name: str, created_at: float = 100.0):
    return SimpleNamespace(name=name, created_at=created_at, call_id="c1")


def _output(*, is_error: bool = False, created_at: float = 100.25):
    return SimpleNamespace(is_error=is_error, created_at=created_at, call_id="c1")


def _event(pairs):
    return SimpleNamespace(zipped=lambda: list(pairs))


def _fire(session, writer, pairs):
    session.fire("function_tools_executed", _event(pairs))
    return writer.tool_calls


def _wire(agent=None, **kwargs):
    session = FakeSession(agent, **kwargs)
    writer = FakeWriter()
    attach_metrics(session, writer)
    return session, writer


def test_a_successful_call_is_attributed_to_the_persona_that_ran_it():
    session, writer = _wire(BillingAgent())
    recorded = _fire(session, writer, [(_call("get_invoice"), _output())])

    assert recorded == [
        {
            "agent": "BillingAgent",
            "tool_name": "get_invoice",
            "succeeded": True,
            "duration_ms": 250,
        }
    ]


def test_a_batch_records_every_call_in_it():
    session, writer = _wire(TriageAgent())
    recorded = _fire(
        session,
        writer,
        [
            (_call("verify_identity"), _output()),
            (_call("knowledge_search"), _output(is_error=True)),
        ],
    )

    assert [row["tool_name"] for row in recorded] == ["verify_identity", "knowledge_search"]
    assert [row["succeeded"] for row in recorded] == [True, False]
    assert {row["agent"] for row in recorded} == {"TriageAgent"}


def test_a_tool_with_no_output_is_not_counted_as_a_failure():
    """A None output means the tool returned nothing to send back to the model.

    Every successful handoff takes that path — the tool raises StopResponse — so
    treating it as an error would report the routing tools as permanently broken
    and make the whole failure column meaningless.
    """
    session, writer = _wire(TriageAgent())
    recorded = _fire(session, writer, [(_call("route_to_billing"), None)])

    assert recorded[0]["succeeded"] is True
    assert recorded[0]["duration_ms"] is None, "no output means no second timestamp to measure"


def test_a_missing_timestamp_is_absent_rather_than_zero():
    """Zero would claim the tool answered instantly, which is a different claim."""
    session, writer = _wire(BillingAgent())
    recorded = _fire(
        session, writer, [(_call("open_dispute", created_at=None), _output(created_at=None))]
    )

    assert recorded[0]["duration_ms"] is None


def test_duration_is_never_negative():
    """Clock skew between the two timestamps must not produce a negative number."""
    session, writer = _wire(BillingAgent())
    recorded = _fire(
        session, writer, [(_call("get_balance", created_at=200.0), _output(created_at=199.0))]
    )

    assert recorded[0]["duration_ms"] == 0


def test_an_unnamed_call_is_skipped_rather_than_recorded_blank():
    session, writer = _wire(BillingAgent())
    recorded = _fire(session, writer, [(_call(""), _output()), (_call("get_balance"), _output())])

    assert [row["tool_name"] for row in recorded] == ["get_balance"]


def test_an_unresolvable_persona_falls_back_without_dropping_the_row():
    """The tool DID run. Losing the row entirely would undercount the tool."""
    session, writer = _wire(raise_on_agent=True)
    recorded = _fire(session, writer, [(_call("get_balance"), _output())])

    assert recorded[0]["agent"] == "UnknownAgent"
    assert recorded[0]["tool_name"] == "get_balance"


def test_telemetry_never_breaks_the_call():
    """A raising writer must not propagate: the caller is mid-conversation, and a
    failed metric is not worth dropping their call for."""
    session = FakeSession(BillingAgent())

    class ExplodingWriter(FakeWriter):
        def record_tool_call(self, **_kwargs):
            raise RuntimeError("database is down")

    attach_metrics(session, ExplodingWriter())
    session.fire("function_tools_executed", _event([(_call("get_balance"), _output())]))


def test_no_writer_means_no_work():
    session = FakeSession(BillingAgent())
    attach_metrics(session, None)
    session.fire("function_tools_executed", _event([(_call("get_balance"), _output())]))
