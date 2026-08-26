"""The opening line, as fixed text rather than a generated one.

WHY THIS FILE EXISTS
--------------------
Measured on a real portal call, from the worker log:

    09:00:22.067  Triage session started
    09:00:25.642  LLM metrics   ttft=3.48s  prompt=2536  cached=0
    09:00:26.287  TTS metrics   ttfb=0.25s
                  -> the caller hears the first syllable ~4.2 s after the
                     session is up, having already waited for everything
                     before it

The greeting was produced by ``session.generate_reply(instructions="ask how you
can help")`` — a full round-trip through a 2.5k-token prompt to a language model,
to obtain a sentence that is the same on every single call. Nearly four seconds
of silence, bought with a request whose answer was never in doubt.

Note what the 3.48 s is NOT. A later turn in the same call sent an UNCACHED
3909-token prompt and came back with ttft=1.12 s, so this is not prefill and it
is not prompt-cache warm-up: it is the first HTTPS request of the process paying
for DNS, TCP and TLS to the provider. Which is why replacing the greeting is
only half the fix — moving the LLM off the opening would otherwise just move
that same cold-connection cost onto the caller's first real question. The other
half is the connection prime in server.py, which pays it in the background while
this line is being spoken.

WHAT THIS COSTS
---------------
The greeting no longer varies, and that is the point rather than a regression: a
support line that opens with a different sentence every time sounds unreliable,
not personable. Everything downstream of the greeting is still generated.

The text carries no customer data by construction — the same rule the generated
version was instructed to follow ("Do NOT mention the caller's name or any
personal details"), except that here it cannot be disobeyed.
"""
from __future__ import annotations

# Keyed by language code, then by what happened in the consent step.
#
# ``asked_granted`` / ``asked_refused`` acknowledge an answer the caller just gave,
# so they must come first in the sentence — a caller who has just said "no" to
# recording needs to hear that it was heard before they hear anything else.
# ``not_asked`` covers the RECORDING_CONSENT_ENABLED=false path, where nothing was
# asked and there is nothing to acknowledge.
_GREETINGS: dict[str, dict[str, str]] = {
    "fr": {
        "asked_granted": "Merci beaucoup. Comment puis-je vous aider aujourd'hui ?",
        "asked_refused": (
            "Très bien, nous continuons sans enregistrement. "
            "Comment puis-je vous aider aujourd'hui ?"
        ),
        "not_asked": "Bonjour, comment puis-je vous aider aujourd'hui ?",
    },
    "en": {
        "asked_granted": "Thank you. How can I help you today?",
        "asked_refused": (
            "Of course, we will continue without recording. How can I help you today?"
        ),
        "not_asked": "Hello, how can I help you today?",
    },
    "ar": {
        "asked_granted": "شكرًا لك. كيف يمكنني مساعدتك اليوم؟",
        "asked_refused": "حسنًا، سنتابع دون تسجيل. كيف يمكنني مساعدتك اليوم؟",
        "not_asked": "مرحبًا، كيف يمكنني مساعدتك اليوم؟",
    },
}

_DEFAULT_LANGUAGE = "fr"
_DEFAULT_SITUATION = "not_asked"


def opening_line(language: str, *, consent_asked: bool, consent_granted: bool) -> str:
    """The sentence the agent speaks first, for ``language`` and the consent outcome.

    Falls back to French rather than raising: an unknown language code is a
    configuration problem, and a caller who hears the wrong language is still
    better served than one who hears a crashed session. The language codes here are
    already validated upstream by ``config.language_policy.resolve_session_language``,
    so the fallback is a guard, not a routine path.
    """
    table = _GREETINGS.get((language or "").lower()[:2], _GREETINGS[_DEFAULT_LANGUAGE])
    if not consent_asked:
        situation = "not_asked"
    else:
        situation = "asked_granted" if consent_granted else "asked_refused"
    return table.get(situation, table[_DEFAULT_SITUATION])
