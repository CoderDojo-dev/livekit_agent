"""COMPOSITION ROOT ONLY (cookbook section 4). Wires providers/agents/hooks, pre-fetches the
caller context, installs PII-masked logging, opens the durable conversation record, and starts
the worker. Conversation writes run off the voice path via ConversationWriter.
"""
from __future__ import annotations

import asyncio
import logging
import time

from agents.memory_brief import format_memory_brief
from agents.triage_agent import TriageAgent
from clients import aclose_all_clients
from clients.context_client import get_context_client
from clients.nms_client import get_nms_client
from config import get_settings
from config.language_policy import resolve_session_language
from conversation.writer import ConversationWriter
from dotenv import load_dotenv
from frontend_events import FrontendEventPublisher
from livekit import agents
from livekit.agents import (
    AgentServer,
    ConversationItemAddedEvent,
    FunctionToolsExecutedEvent,
    JobContext,
)
from livekit.agents.llm import ChatMessage
from observability.log_masking import install_pii_masking
from observability.metrics_hook import attach_metrics
from providers._resilience import monitor_room_resilience
from providers.noise_cancellation import build_noise_cancellation
from providers.session_factory import build_agent_session
from session import SessionUserData

from observability_kit import configure_tracer, install_log_correlation, serve_metrics

load_dotenv()
root_logger = logging.getLogger()
if not root_logger.handlers:
    logging.basicConfig(level=logging.INFO)
install_pii_masking()
from providers.tts_audit import install_tts_audit

install_tts_audit()

logger = logging.getLogger("agent-worker")

settings = get_settings()
CALLER_MSISDN_ATTRIBUTE = "telecom.caller_msisdn"

# Process-level, not per job. A worker that has taken no call yet must still answer a scrape:
# otherwise Prometheus reports it down and the fleet view lies. Never raises - a metrics port
# that cannot bind must not stop the worker answering the phone.
if settings.metrics_port:
    serve_metrics(settings.metrics_port)
# The worker has no request middleware to bind an id, but its own log records should still carry
# the field so one formatter works across the whole platform.
install_log_correlation()


def _prewarm(proc) -> None:
    """Per-process warm-up, run BEFORE a job is ever assigned to this process.

    ``AgentServer`` keeps idle processes ready (num_idle_processes below) but, without
    a setup function, an idle process is only idle -- it has imported the code and done
    nothing else, so the first call it takes pays for every lazily-initialised thing on
    the caller's line.

    Silero is the one that matters here. ``silero.VAD.load()`` builds an ONNX inference
    session; measured in this image it costs ~120 ms the first time in a process and
    ~30 ms afterwards, because the plugin caches the loaded model at module level. That
    is a small number, and it is quoted rather than hidden: this is not where the
    seconds are. It is here because it belongs here -- the work is per-process, not
    per-call, and paying it while nobody is waiting is free.

    The handle is stashed on ``proc.userdata`` for anything that wants it, but the real
    effect is the warm module-level cache the per-job ``build_vad`` then hits.

    Never raises. A worker that cannot pre-warm must still answer the phone: the same
    load runs again inside the job, where a genuine failure will surface with the call
    it belongs to instead of taking the whole process down at startup.
    """
    try:
        from providers.vad import build_vad

        proc.userdata["vad"] = build_vad(settings.vad_min_silence)
        logger.info("prewarm: silero VAD session ready")
    except Exception as exc:
        logger.warning("prewarm skipped (%s); the first call will pay the model load", exc)


server = AgentServer(
    num_idle_processes=1,
    job_memory_warn_mb=768,
    setup_fnc=_prewarm,
)


async def _prefetch_user_data(
    language: str,
    participant,
) -> SessionUserData:
    """Load Customer-360 from trusted signed participant attributes."""
    user_data = SessionUserData(language=language)
    msisdn = participant.attributes.get(
        CALLER_MSISDN_ATTRIBUTE,
        "",
    ).strip()

    if not msisdn:
        logger.info("no trusted caller MSISDN attribute")
        return user_data

    snapshot = await get_context_client().get_snapshot(msisdn)
    if snapshot is not None:
        user_data.customer_context = snapshot
        # The caller's saved preference is a candidate, not an override. Before
        # this, an unvalidated CRM value replaced the French default outright,
        # which is why calls sometimes opened in Arabic.
        user_data.language = resolve_session_language(
            supported=settings.languages,
            default_language=settings.default_language,
            saved_preference=snapshot.preferred_language,
        )
        # Cross-call memory. Advisory: a failure returns an empty brief and the call opens
        # exactly as it did before, which is why it is not worth failing a call over.
        user_data.caller_memory = (
            await get_context_client().get_caller_memory(snapshot.customer_id) or {}
        )
        logger.info(
            "context prefetched: customer_id=%s vip=%s language=%s memory=%s",
            snapshot.customer_id,
            snapshot.is_vip,
            user_data.language,
            bool(user_data.caller_memory.get("available")),
        )
    else:
        logger.info("no context snapshot for trusted calling line")
    return user_data


def _open_conversation(ctx: JobContext, user_data: SessionUserData) -> ConversationWriter:
    """Start the conversation writer and open the call record (off the voice path)."""
    writer = ConversationWriter()
    writer.start()
    customer = user_data.customer_context
    user_data.conversation_writer = writer
    user_data.session_db_id = writer.start_session(
        customer_id=customer.customer_id if customer else None,
        subscription_id=getattr(customer, "subscription_id", None) if customer else None,
        msisdn=customer.msisdn if customer else None,
        livekit_room=getattr(ctx.room, "name", None),
        recording_consent=user_data.recording_consent,
    )
    return writer


async def _cancel_task(task: asyncio.Task) -> None:
    """Shutdown hook: stop the priming task if the call ended before it finished.

    A call that lasts less than the provider's first handshake would otherwise leave
    the task still awaiting a socket while the job tears down, which is how a worker
    logs a spurious "Task was destroyed but it is pending" at the end of a short call.
    """
    if task.done():
        return
    task.cancel()
    try:
        await task
    except (asyncio.CancelledError, Exception):  # nothing here is worth reporting
        pass


async def _prime_llm_connection(session) -> None:
    """Open the HTTPS connection to the LLM provider while the greeting is being spoken.

    THE OTHER HALF OF THE FIXED GREETING (see agents/greeting.py).

    On a real call the first LLM request of the process reported ttft=3.48 s, while a
    later request in the SAME call sent a larger, fully uncached prompt and reported
    ttft=1.12 s. The difference is not prefill and not the provider's prompt cache --
    it is DNS, TCP and TLS to the provider, paid once, by whichever request happens to
    go first.

    Moving the greeting off the model would therefore not have removed those seconds,
    only relocated them onto the caller's first real question, which is a worse place
    for them: a caller who has just asked something is actively waiting, whereas a
    caller listening to a greeting is not. This spends that cost in the gap instead --
    the greeting takes ~2 s to speak and the caller then takes seconds more to say what
    they want, so by the time the first real request is made the connection is live.

    The request is deliberately trivial and the stream is abandoned after the first
    chunk, so the spend is a couple of tokens. It is issued against ``session.llm``
    rather than through the session, so it produces no speech, no chat-context entry
    and no metrics event -- which also means those tokens are not attributed to a
    persona in agent_usage_events. That is the intended trade: this is infrastructure
    warm-up, not conversation, and counting it against a persona would make the usage
    surfaces less truthful, not more.

    Never raises, and never delays anything: it runs as a detached task, and a provider
    that refuses it simply leaves the first real request to pay what it would have paid
    anyway.

    ONE COUPLING WORTH KNOWING ABOUT. ``session.llm`` is a FallbackAdapter, and the
    adapter marks a provider unavailable when a generation raises — so if this ping is
    the request that meets a transient 5xx, the call opens on the fallback provider
    rather than the primary. That is the adapter doing exactly what it is for, and it is
    self-healing (a recovery task restores the primary as soon as it answers again), but
    it does mean the prime is not perfectly inert. Abandoning the stream after the first
    chunk is not affected: closing a stream raises CancelledError, which is a
    BaseException and therefore passes straight through the adapter's ``except
    Exception`` without touching the availability flags.
    """
    from livekit.agents.llm import ChatContext

    llm = getattr(session, "llm", None)
    if llm is None:
        return
    try:
        chat_ctx = ChatContext.empty()
        chat_ctx.add_message(role="user", content="ping")
        stream = llm.chat(chat_ctx=chat_ctx)
        async with stream:
            async for _ in stream:
                break  # the connection is what we came for, not the answer
        logger.info("llm connection primed")
    except Exception as exc:
        logger.debug("llm connection prime skipped: %s", exc)


def _derive_disposition(user_data: SessionUserData) -> str:
    """How this call ended, in conversation.call_sessions.final_disposition's own vocabulary.

    P1-2 - the column, its CHECK constraint and the writer parameter all existed, but the single
    shutdown call site never passed a value, so every row was NULL and every disposition-derived
    read (kpis, analytics_trend, telemetry_timeline, session_detail, the /sessions filter)
    reported zero or "unknown". This decides nothing new: it reads state the session already
    maintains and maps it onto the four values the CHECK constraint permits.

    Escalation wins over a graceful close: a completed SIP transfer raises StopResponse and the
    caller's leg is gone, so end_conversation cannot also have run. "dropped" is the fallback
    rather than "resolved" - a call that ended without the agent closing it did not demonstrably
    resolve anything, and guessing otherwise would inflate the very KPI this makes truthful.
    """
    if user_data.human_transfer_outcome or user_data.escalation_reason:
        return "escalated"
    if user_data.conversation_ending:
        return "resolved"
    if user_data.caller_turn_index == 0:
        return "abandoned"
    return "dropped"


@server.rtc_session(agent_name=settings.livekit_agent_name.strip())
async def entrypoint(ctx: JobContext) -> None:
    """Assemble and start a Triage voice session for the configured language."""
    configure_tracer("agent-worker")
    # SESSION_LANGUAGE is a spike/console convenience; DEFAULT_LANGUAGE is the
    # platform default. Both are validated, so a bad env value cannot start a
    # call in a language with no preset.
    language = resolve_session_language(
        supported=settings.languages,
        default_language=settings.default_language,
        saved_preference=settings.session_language,
    )
    room_name = getattr(ctx.room, "name", None)
    participant = await ctx.wait_for_participant()
    logger.info("agent job received room=%s language=%s", room_name, language)

    # THE STARTUP BUDGET, measured rather than assumed.
    #
    # On the call that prompted this work, 20.8 s elapsed between the job arriving and
    # the caller hearing anything, and the log said only where two of those seconds
    # went. Guessing which phase owns the rest is how the wrong thing gets optimised,
    # so every phase is now timed and reported on one line at the end. Four
    # perf_counter reads and one log record: it cannot itself be the problem.
    phases: dict[str, float] = {}
    mark = time.perf_counter()

    def _lap(name: str) -> None:
        nonlocal mark
        now = time.perf_counter()
        phases[name] = round(now - mark, 3)
        mark = now

    # The caller snapshot and the geographic keyterms are INDEPENDENT: the snapshot
    # feeds the persona and the language, the keyterms feed the transcriber's
    # vocabulary, and neither reads the other. Running them one after the other simply
    # added a second network round-trip to the front of every call. (Inside the
    # prefetch, the caller-memory read genuinely does depend on the snapshot's
    # customer_id, so that pair stays sequential.)
    #
    # return_exceptions is not used: both helpers already degrade to a safe value
    # internally -- the prefetch to an empty SessionUserData, the keyterms to an empty
    # list -- so neither can raise here, and adding a handler would only hide it if
    # that ever stopped being true.
    user_data, keyterms = await asyncio.gather(
        _prefetch_user_data(language, participant),
        get_nms_client().get_geo_keyterms(language),
    )
    _lap("prefetch")

    # The snapshot can move the session's language (a validated saved preference), and
    # the keyterms above were requested for the language we started with. When it moved,
    # ask again for the right one rather than announcing French place-name spellings to
    # an Arabic transcriber. In the ordinary case the language did not move and this
    # costs nothing; when it did, it costs exactly the one round-trip the sequential
    # version always paid.
    if user_data.language != language:
        keyterms = await get_nms_client().get_geo_keyterms(user_data.language)
        _lap("keyterms_relang")

    language = user_data.language
    session = build_agent_session(settings, language, keyterms)
    session.userdata = user_data
    _lap("build_session")

    memory_brief = format_memory_brief(user_data.caller_memory)

    frontend_events = FrontendEventPublisher(ctx.room)
    writer = _open_conversation(ctx, user_data)
    _lap("open_conversation")

    async def _finish_conversation() -> None:
        # Peak of the ACCUMULATED frustration level, not the worst single sentence.
        #
        # `-min(sentiment_history)` recorded a call at maximum frustration the moment one turn
        # scored negative, which made the metric binary in practice: almost every call was 0.0,
        # and any call with one sharp remark was 1.0. The accumulated level answers the question
        # the column is actually asked -- how wound up did this caller get -- and it climbs over
        # several turns rather than in one.
        writer.finish_session(
            disposition=_derive_disposition(user_data),
            max_frustration=round(getattr(user_data, "peak_frustration", 0.0), 3),
            recording_consent=user_data.recording_consent,
        )
        await writer.aclose()

    ctx.add_shutdown_callback(_finish_conversation)
    ctx.add_shutdown_callback(frontend_events.aclose)
    ctx.add_shutdown_callback(attach_metrics(session, writer))
    ctx.add_shutdown_callback(aclose_all_clients)  # release httpx pools (patch #10)

    @session.on("conversation_item_added")
    def _on_conversation_item_added(event: ConversationItemAddedEvent):
        item = event.item
        if not isinstance(item, ChatMessage):
            return
        text = item.text_content
        if not text:
            return
        if item.role == "user":
            logger.info("🎤 Caller: %s", text)
        elif item.role == "assistant":
            logger.info("🤖 Agent: %s", text)
            # P0-3 - persist the agent half of the transcript. The text is already in
            # hand here; before this it was logged and discarded, so every stored
            # conversation was a monologue. Same writer, same queue, same table and
            # the same enqueue-only contract as the caller side: nothing here touches
            # the voice path, and a DB outage still degrades to a dropped row.
            try:
                persona = type(session.current_agent).__name__
            except Exception:  # no active agent yet; attribution is optional
                persona = None
            writer.record_turn(
                speaker="agent",
                text=text,
                active_agent=persona,
                language=getattr(user_data, "language", None),
            )

    @session.on("function_tools_executed")
    def _on_function_tools_executed(event: FunctionToolsExecutedEvent):
        names = [fc.name for fc in event.function_calls] if event.function_calls else []
        if names:
            logger.info("🛠️✅ Tools executed: %s", ", ".join(names))
            frontend_events.publish_tool_batch(event)

    nc = build_noise_cancellation(settings.noise_cancellation)
    monitor_room_resilience(ctx.room, session, user_data)
    _lap("wiring")
    if nc is None:
        await session.start(agent=TriageAgent(language=language, memory_brief=memory_brief), room=ctx.room)
    else:
        try:
            from livekit.agents import room_io

            await session.start(
                agent=TriageAgent(language=language, memory_brief=memory_brief),
                room=ctx.room,
                room_options=room_io.RoomOptions(
                    audio_input=room_io.AudioInputOptions(noise_cancellation=nc),
                ),
            )
        except Exception as exc:
            logger.warning("noise-cancellation room options unavailable (%s); plain start", exc)
            await session.start(agent=TriageAgent(language=language, memory_brief=memory_brief), room=ctx.room)
    _lap("session_start")

    # Detached on purpose: the greeting is already being spoken by TriageAgent.on_enter
    # and must not wait on this. See _prime_llm_connection for what it buys and why it
    # cannot be allowed to fail the call. Held in a local so the task is not garbage
    # collected mid-flight, which asyncio permits for a task nobody references.
    prime_task = asyncio.create_task(_prime_llm_connection(session))
    ctx.add_shutdown_callback(lambda: _cancel_task(prime_task))

    # `prewarmed` is reported from the JOB, not from _prewarm itself, and deliberately so.
    # The setup function runs during process initialisation, before the child's logging is
    # fully wired to the parent, so an INFO line emitted inside it does not reach
    # `docker logs` -- which would leave the pre-warm in exactly the state the knowledge
    # warm-up was in: possibly doing nothing, with no way to tell. Reading the userdata it
    # was supposed to fill answers the question from a place where logs demonstrably work.
    prewarmed = "vad" in getattr(getattr(ctx, "proc", None), "userdata", {})
    logger.info(
        "Triage session started room=%s prewarmed=%s startup_budget_s=%s total=%.3f",
        room_name,
        prewarmed,
        phases,
        round(sum(phases.values()), 3),
    )


if __name__ == "__main__":
    root_logger.handlers.clear()
    agents.cli.run_app(server)
