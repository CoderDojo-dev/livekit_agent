"""No deterministic line may arrive in a language the caller is not speaking.

THE SYMPTOM THIS PINS
---------------------
"the agent suddenly answered in another language." The prompt-corruption half of
that is covered by test_language_switch_integrity. This is the other half, and it
has nothing to do with the model: the transfer lines, refusals and clarification
offers are DETERMINISTIC strings picked out of per-language tables, and those
tables each used to fall back on their own. Some fell back to English, one to
French, one indexed directly and could raise. On a platform whose default is
French, an English fallback is not a safe default -- it is the bug, spoken aloud.

The tables are read out of the modules rather than listed here, so a table added
tomorrow is covered by this test today.
"""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("CARTESIA_API_KEY", "test-key")

SUPPORTED = ("fr", "ar", "en")
DEFAULT = "fr"

# Latin letters are useless for telling French from English, and both share an
# alphabet. Arabic does not, which makes ONE direction cheaply checkable: a line
# served for "fr" or "en" must contain no Arabic script, and a line served for
# "ar" must contain some.
_ARABIC = range(0x0600, 0x0700)


def _has_arabic(text: str) -> bool:
    return any(ord(character) in _ARABIC for character in text)


def _spoken_tables() -> dict[str, dict[str, str]]:
    """Every per-language table of lines the caller actually HEARS.

    Deliberately excludes tables whose values are directives written FOR the
    model (which are English by design and never spoken); those are recognised
    by the instruction they all open with.
    """
    from tools import clarification_tools, escalation_tools

    found: dict[str, dict[str, str]] = {}
    for module in (escalation_tools, clarification_tools):
        for name, value in vars(module).items():
            # A table is recognised by its SHAPE -- a dict keyed by exactly the
            # supported languages, holding strings. No name convention is
            # involved: that is what keeps a table added tomorrow covered.
            if not isinstance(value, dict) or set(value) != set(SUPPORTED):
                continue
            if not all(isinstance(line, str) for line in value.values()):
                continue
            if value[DEFAULT].startswith("Do not transfer yet"):
                continue  # a directive to the model, not a line to the caller
            found[f"{module.__name__}.{name}"] = value
    return found


def test_there_are_spoken_tables_to_check():
    """Guards the recogniser: a rename would otherwise empty it silently."""
    tables = _spoken_tables()
    assert tables, "no spoken line tables found - the recogniser has drifted"


@pytest.mark.parametrize("language", SUPPORTED)
def test_every_spoken_table_covers_every_language(language: str):
    for name, table in _spoken_tables().items():
        assert table.get(language), f"{name} has no line for {language}"


def test_a_french_call_never_hears_arabic_script():
    for name, table in _spoken_tables().items():
        assert not _has_arabic(table["fr"]), f"{name}['fr'] contains Arabic script"
        assert not _has_arabic(table["en"]), f"{name}['en'] contains Arabic script"
        assert _has_arabic(table["ar"]), f"{name}['ar'] is not actually Arabic"


def test_the_fallback_is_french_and_never_english():
    """The heart of it. An unknown or missing language must land on the platform
    default, because a stray ENGLISH sentence mid-call is the reported symptom."""
    from config.language_policy import spoken_line

    table = {"fr": "phrase", "ar": "جملة", "en": "sentence"}
    for unknown in (None, "", "de", "zz", "  ", "klingon"):
        assert spoken_line(table, unknown) == "phrase", f"{unknown!r} did not fall back to French"

    # A language that IS supported is still honoured, obviously.
    for code in SUPPORTED:
        assert spoken_line(table, code) == table[code]

    # And locale suffixes are the same language, not an unknown one.
    assert spoken_line(table, "fr-FR") == "phrase"
    assert spoken_line(table, "ar-TN") == table["ar"]
    assert spoken_line(table, "en_US") == table["en"]


def test_a_table_missing_french_raises_rather_than_guessing():
    """A missing default is a coding error, not a caller-facing situation. Failing
    loudly in a test beats picking an arbitrary language in production."""
    from config.language_policy import spoken_line

    with pytest.raises(KeyError):
        spoken_line({"en": "sentence"}, "de")


def test_no_spoken_table_falls_back_on_its_own():
    """Every table must go through the one helper. A `.get(lang, TABLE["en"])`
    anywhere is a second fallback decision, which is how they drifted apart."""
    import pathlib

    root = pathlib.Path(__file__).resolve().parents[2] / "src"
    offenders = [
        f"{path.relative_to(root)}:{number}"
        for path in root.rglob("*.py")
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if '["en"])' in line and ".get(" in line
    ]
    assert not offenders, f"these still fall back to English on their own: {offenders}"
