"""TTFA/TTFT + usage metrics hook (cookbook section 13, Blueprint section 16).

Attaches non-blocking listeners to an AgentSession: per-component metrics are logged via the SDK
helper, time-to-first-audio is derived from the end-of-utterance timestamp, and TTFA/TTFT are
exported to OpenTelemetry (no-op until a collector is configured). Adds zero latency to the reply.
"""
from __future__ import annotations

import logging
import time
from typing import Any

from livekit.agents import AgentStateChangedEvent, MetricsCollectedEvent, metrics

from observability_kit import record_ttfa, record_ttft

logger = logging.getLogger(__name__)


def _token_count(metric: object, primary: str, fallback: str) -> int | None:
    value = getattr(metric, primary, None)
    if value is None:
        value = getattr(metric, fallback, None)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def attach_metrics(session, writer=None):
    """Wire usage collection + TTFA/TTFT logging/export onto ``session``; return a shutdown callback."""
    usage_collector = metrics.UsageCollector()
    last_eou_metrics: dict[str, Any] = {"value": None}

    @session.on("metrics_collected")
    def _on_metrics_collected(ev: MetricsCollectedEvent) -> None:
        metric = ev.metrics
        metric_type = getattr(metric, "type", None)
        if metric_type == "eou_metrics":
            last_eou_metrics["value"] = metric
        if metric_type == "llm_metrics":
            ttft = getattr(metric, "ttft", None)
            if isinstance(ttft, (int, float)) and not isinstance(ttft, bool) and ttft > 0:
                record_ttft(float(ttft))
            input_tokens = _token_count(metric, "prompt_tokens", "input_tokens")
            output_tokens = _token_count(metric, "completion_tokens", "output_tokens")
            if writer is not None and input_tokens is not None and output_tokens is not None:
                try:
                    persona = type(session.current_agent).__name__
                except Exception:
                    persona = "UnknownAgent"
                writer.record_llm_usage(
                    agent=persona,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    provider=getattr(metric, "provider", None),
                    model=getattr(metric, "model_name", None),
                )
        metrics.log_metrics(metric)
        usage_collector.collect(metric)

    @session.on("agent_state_changed")
    def _on_agent_state_changed(ev: AgentStateChangedEvent) -> None:
        eou = last_eou_metrics["value"]
        if ev.new_state == "speaking" and eou is not None:
            try:
                ttfa = time.time() - eou.timestamp  # EOUMetrics.timestamp is confirmed
                logger.info("time_to_first_audio_seconds=%.3f", ttfa)
                record_ttfa(ttfa)  # export time-to-first-audio
            except Exception as exc:
                logger.debug("ttfa computation skipped: %s", exc)

    @session.on("function_tools_executed")
    def _on_function_tools_executed(ev: Any) -> None:
        """Record every finished tool call against the persona that ran it.

        THE ONE PLACE THIS IS KNOWABLE. The SDK fires this once per batch of tool
        calls with the calls and their outputs zipped together, and the session
        still holds the agent that was speaking. Downstream nothing does: the
        execution ledger has no persona column, and a Prometheus counter has no
        agent label and forgets after its retention window.

        Wrapped whole in try/except and never awaited. A telemetry write must not
        be able to delay a reply or fail a call -- if this raises, the caller
        should still be answered, and the only casualty is one missing row.
        """
        if writer is None:
            return
        try:
            persona = type(session.current_agent).__name__
        except Exception:
            persona = "UnknownAgent"
        try:
            for call, output in ev.zipped():
                name = getattr(call, "name", None)
                if not name:
                    continue
                # A missing output means the tool returned nothing to send back
                # (StopResponse, or an invalid output). That is not a failure --
                # handoffs take that path on every successful transfer -- so only
                # an explicit is_error counts as failed.
                failed = bool(getattr(output, "is_error", False)) if output is not None else False
                duration_ms: int | None = None
                started = getattr(call, "created_at", None)
                finished = getattr(output, "created_at", None) if output is not None else None
                if isinstance(started, (int, float)) and isinstance(finished, (int, float)):
                    duration_ms = max(0, int((finished - started) * 1000))
                writer.record_tool_call(
                    agent=persona,
                    tool_name=str(name),
                    succeeded=not failed,
                    duration_ms=duration_ms,
                )
        except Exception as exc:  # never let telemetry break a call
            logger.debug("tool-call telemetry skipped: %s", exc)

    async def log_usage() -> None:
        logger.info("usage_summary=%s", usage_collector.get_summary())

    return log_usage