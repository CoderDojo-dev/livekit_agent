"""Triage agent: consent, greeting, FAQ lookup, routing, and escalation."""

from __future__ import annotations

import logging

from config.settings import get_settings
from mcp_clients.knowledge_toolset import build_knowledge_toolset
from providers.tts import build_persona_tts
from tasks.consent_task import ConsentTask
from tools.clarification_tools import request_clarification
from tools.escalation_tools import caller_refused_manager, escalate_to_manager
from tools.routing_tools import (
    route_to_account_services,
    route_to_billing,
    route_to_technical,
)
from tools.ticket_tools import check_customer_tickets, get_ticket_state
from tools.voice_flow import persona_tts

from agents.base_agent import BaseTelecomAgent
from agents.greeting import opening_line

logger = logging.getLogger(__name__)

_LANG_NAMES = {"fr": "French", "ar": "Arabic", "en": "English"}

_INSTRUCTIONS = (
    "You are the first point of contact on a telecom customer-support line. "
    "You MUST speak ONLY in {language}. Never switch to another language.\n"
    "Determine the caller's need and either answer or route it.\n"
    "For general offers, procedures, and FAQs, call knowledge_search with a "
    "concise English query, then answer in {language} and cite the source.\n"
    "For personal billing, invoices, balances, or payments, call route_to_billing.\n"
    "For SIM, network, or connectivity issues, call route_to_technical.\n"
    "For the caller's phone line, phone number, plan, recharge, or roaming, "
    "call route_to_account_services.\n"
    "For a human advisor, call escalate_to_manager.\n"
    "For an ambiguous request, call request_clarification.\n"
    "If the caller asks about an existing ticket or its progress, call "
    "check_customer_tickets (or get_ticket_state with their reference) and tell them "
    "where it stands.\n"
    "If the caller says a problem is solved, or wants a ticket resolved, updated or "
    "withdrawn, call route_to_technical: only that service can change a ticket.\n"
    "Keep replies short. Never invent data.\n"
    "Do not reveal a customer's name or personal details before identity "
    "verification succeeds."
)


class TriageAgent(BaseTelecomAgent):
    """Starting persona for consent, triage, FAQ, and specialist routing."""

    def __init__(self, language: str = "fr", memory_brief: str = "") -> None:
        selected_language = language if language in _LANG_NAMES else "fr"
        lang_name = _LANG_NAMES[selected_language]

        # Only the entry persona carries the brief. A specialist reached by handoff inherits
        # the conversation, so whatever mattered has already been said in it; repeating the
        # block on every persona would spend tokens to tell the model what it just read.
        super().__init__(
            core_instructions=_INSTRUCTIONS.format(language=lang_name) + memory_brief,
            core_factory=lambda name: _INSTRUCTIONS.format(language=name) + memory_brief,
            capabilities={"knowledge_search"},
            tools=[
                request_clarification,
                check_customer_tickets,
                get_ticket_state,
                route_to_account_services,
                route_to_billing,
                route_to_technical,
                escalate_to_manager,
                caller_refused_manager,
                build_knowledge_toolset(),
            ],
            tts=build_persona_tts(selected_language, "triage"),
        )
        self._language = selected_language
        self._lang_name = lang_name

    async def on_enter(self) -> None:
        """Collect consent, then greet without disclosing customer PII."""
        logger.info("triage agent entered language=%s", self._language)
        user_data = self.session.userdata

        if not get_settings().recording_consent_enabled:
            # Interrupteur de developpement : la collecte est sautee, mais toute
            # la logique de consentement (ConsentTask) reste en place et intacte.
            if user_data.recording_consent is None:
                user_data.recording_consent = False
            consent_just_collected = False
            logger.info("consent flow desactive (RECORDING_CONSENT_ENABLED=false)")
        elif user_data.recording_consent is None:
            granted = await ConsentTask(
                language=self._language,
                chat_ctx=self.chat_ctx.copy(exclude_instructions=True),
                tts=persona_tts(self.tts),
            )
            user_data.recording_consent = bool(granted)
            consent_just_collected = True
        else:
            consent_just_collected = False

        # Acknowledge the consent answer AND offer help in ONE short turn.
        #
        # SPOKEN, NOT GENERATED. This used to be session.generate_reply() with an
        # instruction telling the model to ask how it can help -- a full round-trip
        # through a 2.5k-token prompt for a sentence that is identical on every
        # call, measured at ttft=3.48s on a real call. See agents/greeting.py for
        # the trace and for why the connection prime in server.py is the other half
        # of this fix. say() goes straight to TTS: measured ttfb 0.25s.
        #
        # add_to_chat_ctx defaults to True, so the model sees that it has already
        # greeted the caller and does not greet them a second time.
        await self.session.say(
            opening_line(
                self._language,
                consent_asked=consent_just_collected,
                consent_granted=bool(user_data.recording_consent),
            )
        )
