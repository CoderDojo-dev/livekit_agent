"""The greeting is fixed text now, so its correctness is a table, not a prompt.

WHY IT IS FIXED: the greeting used to be produced by session.generate_reply() — a full
round-trip through a 2.5k-token prompt to obtain a sentence that is the same on every
call, measured at ttft=3.48 s on a real call while the caller heard silence. See
agents/greeting.py for the trace.

Moving it into a table trades one risk for another. The model could be relied on to
answer in the language it was told to; a table can simply be missing a language, or fall
back to French without anybody noticing until an Arabic caller hears "Bonjour". These
tests are what make the table as trustworthy as the prompt was.
"""
from __future__ import annotations

import pytest
from agents.greeting import _GREETINGS, opening_line

SUPPORTED = ("fr", "en", "ar")


@pytest.mark.parametrize("language", SUPPORTED)
@pytest.mark.parametrize(
    ("consent_asked", "consent_granted"),
    [(False, False), (True, True), (True, False)],
)
def test_every_language_and_consent_outcome_has_a_line(language, consent_asked, consent_granted):
    line = opening_line(language, consent_asked=consent_asked, consent_granted=consent_granted)
    assert line and line.strip(), f"{language} has no line for this consent outcome"


@pytest.mark.parametrize("language", SUPPORTED)
def test_the_three_outcomes_are_distinct(language):
    """A caller who just refused recording must not hear the same words as one who agreed.

    The whole reason the consent branches exist is to acknowledge the answer the caller
    just gave; three identical strings would keep the branch and lose the point of it.
    """
    lines = {
        opening_line(language, consent_asked=False, consent_granted=False),
        opening_line(language, consent_asked=True, consent_granted=True),
        opening_line(language, consent_asked=True, consent_granted=False),
    }
    assert len(lines) == 3


def test_consent_granted_flag_is_ignored_when_consent_was_not_asked():
    """RECORDING_CONSENT_ENABLED=false forces recording_consent to False, not None.

    TriageAgent passes that value through as consent_granted, so if the "not asked" path
    read it, the disabled-consent deployment would greet every caller by telling them it
    will continue without recording — announcing a policy nobody asked about.
    """
    asked_nothing_a = opening_line("fr", consent_asked=False, consent_granted=False)
    asked_nothing_b = opening_line("fr", consent_asked=False, consent_granted=True)
    assert asked_nothing_a == asked_nothing_b


def test_unknown_language_falls_back_to_the_platform_default():
    assert opening_line("zz", consent_asked=False, consent_granted=False) == _GREETINGS["fr"][
        "not_asked"
    ]
    assert opening_line("", consent_asked=False, consent_granted=False) == _GREETINGS["fr"][
        "not_asked"
    ]


def test_a_regional_tag_still_resolves_to_its_language():
    """resolve_session_language yields two-letter codes, but a CRM value like "fr-TN"
    reaching here must not silently drop to the fallback branch for the wrong reason."""
    assert opening_line("fr-TN", consent_asked=False, consent_granted=False) == _GREETINGS["fr"][
        "not_asked"
    ]
    assert opening_line("ar-TN", consent_asked=False, consent_granted=False) == _GREETINGS["ar"][
        "not_asked"
    ]


@pytest.mark.parametrize("language", SUPPORTED)
def test_no_line_carries_customer_data_placeholders(language):
    """The generated version was INSTRUCTED not to name the caller; this one cannot.

    A format placeholder left in the table would be both a leak vector and a broken
    sentence, so the absence of substitution is asserted rather than assumed.
    """
    for line in _GREETINGS[language].values():
        assert "{" not in line and "}" not in line
        assert "%s" not in line
