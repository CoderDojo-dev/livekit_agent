"""Integration tests for `instrument_app` against a real FastAPI app.

These are the tests that would have caught the two things a unit test cannot see: that the route
LABEL is the template rather than the resolved path, and that the correlation id is bound while
the handler runs rather than only around it.
"""
from __future__ import annotations

import logging

import pytest

fastapi = pytest.importorskip("fastapi")
pytest.importorskip("fastapi.testclient")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from observability_kit import metrics  # noqa: E402
from observability_kit.correlation import CORRELATION_HEADER, current_correlation_id  # noqa: E402
from observability_kit.instrument import UNMATCHED_ROUTE, instrument_app  # noqa: E402

VALID_TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    seen: dict[str, str | None] = {}

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/api/v1/things/{thing_id}")
    def read_thing(thing_id: str) -> dict:
        # Captured from INSIDE the handler: binding the id around the handler but not during it
        # would defeat the whole point.
        seen["inside"] = current_correlation_id()
        return {"thing_id": thing_id}

    @app.get("/api/v1/boom")
    def boom() -> dict:
        raise RuntimeError("handler exploded")

    @app.get("/api/v1/logs")
    def logs() -> dict:
        logging.getLogger("test.handler.logger").warning("a line from inside the handler")
        return {}

    instrument_app(app, "test-service")
    test_client = TestClient(app, raise_server_exceptions=False)
    test_client.seen = seen  # type: ignore[attr-defined]
    return test_client


def _exposition(client: TestClient) -> str:
    return client.get("/metrics").text


# --- the exposition endpoint ------------------------------------------------------------------
def test_metrics_endpoint_is_served(client: TestClient) -> None:
    response = client.get("/metrics")
    assert response.status_code == 200
    assert "text/plain" in response.headers["content-type"]


def test_metrics_endpoint_is_absent_from_the_openapi_schema(client: TestClient) -> None:
    # It is infrastructure, not part of the API contract.
    assert "/metrics" not in client.get("/openapi.json").json()["paths"]


# --- route cardinality ------------------------------------------------------------------------
def test_the_route_label_is_the_template_not_the_resolved_path(client: TestClient) -> None:
    """The single most important assertion in this file.

    One series for the route, not one per thing id, forever.
    """
    client.get("/api/v1/things/abc")
    client.get("/api/v1/things/def")
    client.get("/api/v1/things/ghi")

    exposition = _exposition(client)
    assert 'route="/api/v1/things/{thing_id}"' in exposition
    for identifier in ("abc", "def", "ghi"):
        assert f'route="/api/v1/things/{identifier}"' not in exposition


def test_an_unmatched_path_collapses_into_one_bucket(client: TestClient) -> None:
    # A path scanner must not be able to mint a time series per probe.
    client.get("/nope/one")
    client.get("/nope/two")
    exposition = _exposition(client)
    assert f'route="{UNMATCHED_ROUTE}"' in exposition
    assert 'route="/nope/one"' not in exposition


def test_probes_and_the_scrape_are_not_measured(client: TestClient) -> None:
    # Measuring the scrape would make the metric that reports load also generate it.
    client.get("/health")
    client.get("/metrics")
    exposition = _exposition(client)
    assert 'route="/health"' not in exposition
    assert 'route="/metrics"' not in exposition


# --- what gets recorded -----------------------------------------------------------------------
def test_a_handled_request_is_counted_with_its_status(client: TestClient) -> None:
    client.get("/api/v1/things/abc")
    assert any(
        'route="/api/v1/things/{thing_id}"' in line and 'status="200"' in line
        for line in _exposition(client).splitlines()
        if line.startswith("telecom_http_requests_total")
    )


def test_a_handler_that_raises_is_still_measured(client: TestClient) -> None:
    """It still happened, and it still took time. A 500 that vanishes from the metrics is the
    one you most need to see."""
    client.get("/api/v1/boom")
    assert any(
        'route="/api/v1/boom"' in line and 'status="500"' in line
        for line in _exposition(client).splitlines()
        if line.startswith("telecom_http_requests_total")
    )


def test_latency_is_observed(client: TestClient) -> None:
    client.get("/api/v1/things/abc")
    assert "telecom_http_request_duration_seconds_bucket" in _exposition(client)


# --- correlation ------------------------------------------------------------------------------
def test_every_response_carries_a_correlation_id(client: TestClient) -> None:
    value = client.get("/api/v1/things/abc").headers[CORRELATION_HEADER]
    assert len(value) == 32  # minted, because the request supplied nothing


def test_a_caller_supplied_id_is_echoed_back(client: TestClient) -> None:
    response = client.get("/api/v1/things/abc", headers={CORRELATION_HEADER: "caller-id"})
    assert response.headers[CORRELATION_HEADER] == "caller-id"


def test_the_id_is_derived_from_a_traceparent_when_there_is_one(client: TestClient) -> None:
    response = client.get(
        "/api/v1/things/abc",
        headers={"traceparent": f"00-{VALID_TRACE_ID}-00f067aa0ba902b7-01"},
    )
    assert response.headers[CORRELATION_HEADER] == VALID_TRACE_ID


def test_the_id_is_bound_while_the_handler_runs(client: TestClient) -> None:
    response = client.get("/api/v1/things/abc", headers={CORRELATION_HEADER: "during-handler"})
    assert client.seen["inside"] == "during-handler"  # type: ignore[attr-defined]
    assert response.headers[CORRELATION_HEADER] == "during-handler"


def test_two_requests_get_different_ids(client: TestClient) -> None:
    first = client.get("/api/v1/things/a").headers[CORRELATION_HEADER]
    second = client.get("/api/v1/things/b").headers[CORRELATION_HEADER]
    assert first != second


def _capture_records(client: TestClient, path: str, correlation_id: str) -> list[logging.LogRecord]:
    records: list[logging.LogRecord] = []

    class Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    handler = Capture()
    root = logging.getLogger()
    previous_level = root.level
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    try:
        client.get(path, headers={CORRELATION_HEADER: correlation_id})
    finally:
        root.removeHandler(handler)
        root.setLevel(previous_level)
    return records


def test_the_id_reaches_log_records_emitted_by_the_handler(client: TestClient) -> None:
    records = _capture_records(client, "/api/v1/logs", "handler-id")
    emitted = [r for r in records if r.name == "test.handler.logger"]
    assert emitted, "the handler's own log record was not captured"
    assert all(getattr(r, "correlation_id", None) == "handler-id" for r in emitted)


def test_an_unhandled_exception_produces_a_correlated_error_line(client: TestClient) -> None:
    """Starlette's own traceback is logged ABOVE all user middleware, so it carries no id.

    Without this line a 500 would be the one event with nothing to join it to the request that
    caused it - which is exactly the event an operator starts from.
    """
    records = _capture_records(client, "/api/v1/boom", "boom-id")
    correlated = [
        r for r in records
        if getattr(r, "correlation_id", None) == "boom-id" and "unhandled exception" in r.getMessage()
    ]
    assert correlated, "no correlated error line for an unhandled exception"
    assert "/api/v1/boom" in correlated[0].getMessage()


# --- safety -----------------------------------------------------------------------------------
def test_instrumenting_a_non_app_does_not_raise() -> None:
    instrument_app(object(), "not-an-app")


def test_instrumenting_twice_does_not_break_the_app() -> None:
    app = FastAPI()

    @app.get("/x")
    def x() -> dict:
        return {}

    instrument_app(app, "twice")
    instrument_app(app, "twice", metrics_path="/metrics2")
    client = TestClient(app)
    assert client.get("/x").status_code == 200
    assert client.get("/metrics").status_code == 200


def test_metrics_still_render_when_the_library_is_missing(monkeypatch) -> None:
    # The degraded path: a 200 with a readable comment, never a 500 on a healthy service.
    monkeypatch.setattr(metrics, "_metrics", {})
    payload, content_type = metrics.render_metrics()
    assert b"not installed" in payload
    assert "text/plain" in content_type


def test_the_id_does_not_leak_from_one_request_to_the_next(client: TestClient) -> None:
    """Why the binding is reset rather than left in place.

    An HTTP/1.1 keep-alive connection serves several requests from the same task. Without the
    reset, request N's id would be handed to request N+1 - a false trail through an incident,
    which is worse than a missing one.
    """
    client.get("/api/v1/things/first", headers={CORRELATION_HEADER: "first-request"})
    second = client.get("/api/v1/things/second")
    assert second.headers[CORRELATION_HEADER] != "first-request"


def test_nothing_is_bound_once_the_request_is_over(client: TestClient) -> None:
    client.get("/api/v1/things/abc", headers={CORRELATION_HEADER: "transient"})
    assert current_correlation_id() is None
