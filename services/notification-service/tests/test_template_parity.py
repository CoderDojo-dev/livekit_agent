"""Every template must render in fr, ar and en, and need the SAME params in each.

A translation that references a placeholder the sender does not build ships a literal `{brace}`
to a customer's phone. `render` swallows the KeyError and returns the unformatted string, so this
failure is silent at runtime - which is exactly why it is asserted here instead.
"""
from __future__ import annotations

import re

import pytest
from notification_service.templates import TEMPLATES, render

LANGUAGES = ("fr", "ar", "en")


def _params(text: str) -> set[str]:
    return set(re.findall(r"{(\w+)}", text))


@pytest.mark.parametrize("name", sorted(TEMPLATES))
def test_every_template_covers_all_three_languages(name: str) -> None:
    for language in LANGUAGES:
        assert TEMPLATES[name].get(language, "").strip(), f"{name}/{language} is empty"


@pytest.mark.parametrize("name", sorted(TEMPLATES))
def test_placeholders_are_identical_across_languages(name: str) -> None:
    variants = {language: _params(TEMPLATES[name][language]) for language in LANGUAGES}
    assert len(set(map(frozenset, variants.values()))) == 1, variants


@pytest.mark.parametrize("name", sorted(TEMPLATES))
def test_a_fully_supplied_template_leaves_no_unresolved_brace(name: str) -> None:
    params = dict.fromkeys(_params(TEMPLATES[name]["fr"]), "X")
    for language in LANGUAGES:
        assert "{" not in render(name, language, params)


def test_unknown_template_renders_empty_rather_than_raising() -> None:
    assert render("no_such_template", "fr", {}) == ""


def test_unknown_language_falls_back_to_the_platform_default() -> None:
    """Deliberate change of behaviour: the fallback is FRENCH, not English.

    This used to assert English, and that assertion was hiding a real defect. The
    lookup was an exact dict hit, so "fr-FR", "FR", "fr_CA" and "" -- all ordinary
    shapes for a CRM import or a browser locale -- missed every French entry and
    silently landed on the English deck. A Tunisian customer whose stored
    preference happened to carry a region suffix was written to in English, and
    nothing logged it, because as far as the code was concerned it had found a
    template.

    French is the platform default (the corpus, the personas and the call all
    default to it), so it is what an unrecognised code should resolve to.
    """
    assert render("ticket_created", "de", {"ticket_id": "T-1"}).startswith("Votre demande")


def test_a_locale_suffix_still_finds_its_language() -> None:
    """The case that was actually broken in production data."""
    for code in ("fr-FR", "FR", "fr_CA", " fr "):
        assert render("ticket_created", code, {"ticket_id": "T-1"}).startswith("Votre demande"), code
    for code in ("ar-TN", "AR"):
        assert "طلبك" in render("ticket_created", code, {"ticket_id": "T-1"}), code
    for code in ("en-GB", "EN"):
        assert render("ticket_created", code, {"ticket_id": "T-1"}).startswith("Your request"), code


def test_an_absent_language_is_french_not_english() -> None:
    for code in ("", None):
        assert render("ticket_created", code, {"ticket_id": "T-1"}).startswith("Votre demande")


def test_every_template_has_a_subject_in_every_language() -> None:
    """An email whose subject is just the brand is indistinguishable in an inbox
    from every other email the platform sends -- and a stream of identical
    subjects from a young domain is what a spam filter is built to catch."""
    from notification_service.templates import SUBJECTS, TEMPLATES, subject

    for name in TEMPLATES:
        assert name in SUBJECTS, f"{name} has no subject line"
        for language in ("fr", "ar", "en"):
            assert SUBJECTS[name].get(language), f"{name}/{language}"
    # And the body and the subject must agree on the language.
    assert subject("ticket_created", "fr-FR", {"ticket_id": "T-1"}).startswith("Votre demande")
