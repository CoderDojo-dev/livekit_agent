"""Offline tests for the Prometheus exposition.

The property that matters most is CARDINALITY. A label is a time series; a label that can take an
unbounded number of values is an outage waiting for enough traffic. Everything here is either a
check that a label is bounded, or a check that a recording helper cannot break a caller.
"""
from __future__ import annotations

import pytest

from observability_kit import metrics


def _exposition() -> str:
    payload, _ = metrics.render_metrics()
    return payload.decode()


def _series(name: str) -> list[str]:
    return [line for line in _exposition().splitlines() if line.startswith(name)]


def test_the_library_is_available_in_this_environment() -> None:
    # If this ever fails the rest degrade to no-ops rather than failing, which is the point -
    # but the suite would then be asserting nothing, so say so out loud.
    assert metrics.metrics_available(), "prometheus_client missing: metric assertions are vacuous"


def test_exposition_renders_with_the_prometheus_content_type() -> None:
    payload, content_type = metrics.render_metrics()
    assert isinstance(payload, bytes)
    assert "text/plain" in content_type


def test_every_instrument_is_declared_with_help_text() -> None:
    # A metric nobody can interpret is a metric nobody uses.
    exposition = _exposition()
    for name in (
        "telecom_http_requests_total",
        "telecom_http_request_duration_seconds",
        "telecom_policy_verdicts_total",
        "telecom_actions_total",
        "telecom_escalations_total",
        "telecom_provider_fallbacks_total",
        "telecom_notifications_total",
        "telecom_voice_ttfa_seconds",
        "telecom_voice_ttft_seconds",
    ):
        assert f"# HELP {name}" in exposition, name


# --- cardinality -----------------------------------------------------------------------------
def test_an_unbounded_label_is_truncated() -> None:
    metrics.incr_action("A" * 500, "succeeded")
    assert all(len(line) < 400 for line in _series("telecom_actions_total"))


def test_a_none_label_becomes_a_named_bucket_not_an_empty_one() -> None:
    metrics.record_ttfa(0.4, language=None)
    assert any('language="unknown"' in line for line in _series("telecom_voice_ttfa_seconds_count"))


def test_a_blank_label_becomes_the_same_bucket() -> None:
    metrics.record_ttfa(0.4, language="   ")
    assert any('language="unknown"' in line for line in _series("telecom_voice_ttfa_seconds_count"))


def test_bounded_keeps_a_normal_value_intact() -> None:
    assert metrics._bounded("EXECUTE_PAYMENT") == "EXECUTE_PAYMENT"
    assert metrics._bounded(200) == "200"


# --- recording -------------------------------------------------------------------------------
def test_http_observation_lands_on_both_instruments() -> None:
    metrics.observe_http("test-service", "GET", "/api/v1/things/{id}", 200, 0.012)
    exposition = _exposition()
    assert 'route="/api/v1/things/{id}"' in exposition
    assert "telecom_http_request_duration_seconds_bucket" in exposition


def test_policy_verdicts_carry_the_rule_that_produced_them() -> None:
    metrics.incr_policy_verdict("PAYMENT_DEFERRAL", "refused", "DEF_CAP")
    assert any(
        'rule="DEF_CAP"' in line and 'verdict="refused"' in line
        for line in _series("telecom_policy_verdicts_total")
    )


def test_notifications_record_a_failure_as_readily_as_a_success() -> None:
    # A notification that did not go out is the one an operator needs to see.
    metrics.incr_notification("sms", "failed")
    assert any(
        'status="failed"' in line for line in _series("telecom_notifications_total")
    )


def test_voice_buckets_resolve_below_one_second() -> None:
    # A caller hears a gap well before a second; buckets above the whole distribution say nothing.
    metrics.record_ttfa(0.3, "fr")
    buckets = [line for line in _series("telecom_voice_ttfa_seconds_bucket") if 'le="0.5"' in line]
    assert buckets, "no sub-second bucket in the TTFA histogram"


# --- robustness ------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "call",
    [
        lambda: metrics.observe_http(None, None, None, None, 0.0),
        lambda: metrics.incr_policy_verdict(None, None, None),
        lambda: metrics.incr_action(None, None),
        lambda: metrics.incr_notification(None, None),
        lambda: metrics.incr_escalation(None),
        lambda: metrics.incr_fallback(None),
        lambda: metrics.record_ttfa(float("nan")),
        lambda: metrics.record_ttft(-1.0),
    ],
)
def test_no_recording_helper_can_break_a_caller(call) -> None:
    # Metrics must never break a call - the doctrine the whole package is written to.
    call()


def test_declaring_instruments_twice_is_harmless() -> None:
    # A re-import (a test reload, a module aliased under two names) must not raise
    # "Duplicated timeseries" and take the service down at import.
    metrics._build()
    metrics._build()
    assert metrics.metrics_available()


# --- the standalone exposition (the agent worker's only route to a scrape) ---------------------
def test_serve_metrics_exposes_what_the_helpers_record() -> None:
    """The chain the worker depends on, asserted end to end.

    `instrument_app` covers the eleven FastAPI services. The worker is a LiveKit job runner with
    no ASGI app, so `serve_metrics` is the ONLY way its four instruments - voice TTFA/TTFT,
    provider fallbacks, escalations - reach Prometheus. If the thread served a different registry
    than the helpers write to, every one of them would be silently unreachable, which is exactly
    the state this replaced.
    """
    import urllib.request

    port = 9401
    assert metrics.serve_metrics(port), "prometheus_client could not bind the exposition"

    metrics.incr_escalation("served_trigger")
    metrics.incr_fallback("served_component")
    metrics.record_ttfa(0.42, "fr")

    with urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics", timeout=5) as response:
        served = response.read().decode()

    assert 'trigger="served_trigger"' in served
    assert 'component="served_component"' in served
    assert 'language="fr"' in served


def test_serving_twice_on_the_same_port_is_a_no_op() -> None:
    # Called at module import; a reload must not try to bind an occupied port and log a scare.
    assert metrics.serve_metrics(9401) is True


def test_serving_on_a_second_port_is_refused_rather_than_silently_ignored() -> None:
    # One exposition per process. Returning False says so instead of pretending it worked.
    assert metrics.serve_metrics(9402) is False
