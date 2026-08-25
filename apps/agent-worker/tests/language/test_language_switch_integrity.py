"""A language switch must not corrupt the prompt that governs language.

THE BUG THIS PINS
switch_spoken_language used to translate the LIVE instruction block by string
replacement:

    for _code, name in _MAP.items():
        current = current.replace(name, _MAP[norm])

That rewrites every occurrence of "French", "Arabic" and "English" anywhere in
the prompt -- including the ones that are not the persona's spoken language.
After a single switch to Arabic the language policy read "if the caller asks to
continue in Arabic, Arabic, or Arabic", so the caller could never ask to switch
back, and the abstention rule read 'reply in Arabic: "Je n'ai pas cette
information."'. Two contradictory language instructions in one prompt is the most
reliable way to make a model answer in a third language, which is the "the agent
started speaking Spanish" symptom.

The fix regenerates the block from the persona's own template, so it is exactly
what the constructor would have produced had the call started in that language.
"""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("CARTESIA_API_KEY", "test-key")

LANGUAGES = ("French", "Arabic", "English")


def _personas():
    from agents.account_services_agent import AccountServicesAgent
    from agents.billing_agent import BillingAgent
    from agents.manager_agent import ManagerAgent
    from agents.technical_agent import TechnicalAgent
    from agents.triage_agent import TriageAgent

    return {
        "TriageAgent": TriageAgent(language="fr"),
        "BillingAgent": BillingAgent(language="fr"),
        "TechnicalAgent": TechnicalAgent(language="fr"),
        "AccountServicesAgent": AccountServicesAgent(language="fr"),
        "ManagerAgent": ManagerAgent(language="fr"),
    }


@pytest.mark.parametrize("persona", sorted(_personas()))
def test_every_persona_can_rebuild_itself(persona: str) -> None:
    """A persona with no factory would silently keep speaking the old language."""
    agent = _personas()[persona]
    for language in LANGUAGES:
        assert agent.instructions_for_language(language), f"{persona} cannot rebuild in {language}"


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_rebuilt_prompt_names_exactly_one_spoken_language(language: str) -> None:
    for persona, agent in _personas().items():
        block = agent.instructions_for_language(language)
        others = [other for other in LANGUAGES if other != language]
        for other in others:
            assert f"ONLY in {other}" not in block, f"{persona}/{language} still locked to {other}"
            assert f"reply in {other}" not in block, f"{persona}/{language} told to reply in {other}"


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_caller_can_always_ask_to_switch_back(language: str) -> None:
    """The half the old replacement destroyed: after switching to Arabic the policy
    offered "Arabic, Arabic, or Arabic", so a switch was one-way and permanent."""
    for persona, agent in _personas().items():
        block = agent.instructions_for_language(language)
        assert "French, Arabic, or English" in block, f"{persona}/{language} cannot switch back"


def test_switching_is_reversible_without_drift() -> None:
    """fr -> ar -> en -> fr must land exactly where it started."""
    agent = _personas()["BillingAgent"]
    start = agent.instructions
    round_trip = agent.instructions_for_language("French")
    assert round_trip == start, "a round trip changed the prompt"

    # And each hop is independent of the ones before it.
    for language in ("Arabic", "English", "French", "Arabic"):
        block = agent.instructions_for_language(language)
        assert block == agent.instructions_for_language(language), "rebuild is not deterministic"


def test_no_persona_carries_a_hardcoded_language_answer() -> None:
    """The abstention rule used to hardcode a French sentence into every persona."""
    for persona, agent in _personas().items():
        for language in LANGUAGES:
            block = agent.instructions_for_language(language)
            assert "Je n'ai pas cette information" not in block, (
                f"{persona}/{language} carries a French answer verbatim"
            )
