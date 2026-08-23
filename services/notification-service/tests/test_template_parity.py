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


def test_unknown_language_falls_back_to_english() -> None:
    assert render("ticket_created", "de", {"ticket_id": "T-1"}).startswith("Your request")
