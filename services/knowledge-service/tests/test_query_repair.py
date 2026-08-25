"""query_repair must add anchors without ever destroying a query.

The safety argument for this module is entirely in the word APPEND: a
substitution has to guess right, an addition cannot lose anything. These tests
pin that property, because a future "improvement" that rewrites instead of
appends would look tidier and be strictly more dangerous.
"""
from __future__ import annotations

from knowledge_service.query_repair import repair


def test_a_clean_query_is_returned_untouched():
    for query in (
        "quels sont les forfaits internet fixes",
        "je ne comprends pas le montant de ma facture",
        "comment porter mon numero",
    ):
        assert repair(query) == query


def test_spelled_out_generation_labels_get_their_anchor():
    # The single most load-bearing token in the troubleshooting docs, and the one
    # a French recogniser is most likely to spell out.
    assert "4G" in repair("mon internet quatre g ne marche plus")
    assert "3G" in repair("je suis bloque en trois g")
    assert "5G" in repair("est ce que la cinq g est disponible")


def test_a_phonetically_spelled_anglicism_gets_its_correct_spelling():
    assert "roaming" in repair("comment activer le rooming internationnal")


def test_a_correctly_spelled_word_never_triggers_an_addition():
    """The rule that made the first draft of this module wrong.

    It appended "reseau" on seeing "signal" - and "signal" is the CORRECT word,
    not a corruption. Measured against the live corpus that single rule turned a
    working question into an empty answer, because the extra token moved the
    query embedding far enough to drop the passage below the gate. Appending is
    not free, so a trigger must be unreachable from the correct spelling.
    """
    for correct in (
        "je n ai plus de signal depuis mon arrivee",
        "comment activer le roaming international",
        "ma facture est trop elevee ce mois-ci",
        "comment changer de forfait mobile",
        "les offres de Tunisie Telecom",
    ):
        assert repair(correct) == correct, f"a clean query must pass through: {correct}"


def test_split_acronyms_are_rejoined():
    assert "USSD" in repair("code u s s d pour consulter mon solde")
    assert "SIM" in repair("ma carte sime ne marche plus")


def test_the_operator_name_survives_being_mangled():
    # Only the half that was mangled is repaired: "tunisie telecomme" already
    # carries "tunisie" as a word, so just "Telecom" is appended. What matters is
    # that both halves of the canonical name end up present.
    for heard in ("tunisi telecom", "tunisie telecomme"):
        repaired = repair(f"les offres de {heard}").lower()
        assert "tunisie" in repaired, heard
        assert "telecom" in repaired, heard
    # Spelled correctly there is nothing to repair, whatever the casing: the
    # canonical term is already a word in the query.
    correct = "les offres de tunisie telecom"
    assert repair(correct) == correct


def test_nothing_is_ever_removed():
    """The property the whole design rests on."""
    for query in (
        "mon internet quatre g ne marche plus",
        "comment activer le rooming internationnal",
        "code u s s d pour consulter mon solde",
        "ma facteur est trop elevee",
    ):
        repaired = repair(query)
        assert repaired.startswith(query), "repair must append, never rewrite"
        for word in query.split():
            assert word in repaired


def test_a_term_already_present_is_not_duplicated():
    repaired = repair("ma carte sim et le code u s s d")
    assert repaired.lower().count("sim") == 1


def test_empty_and_blank_queries_are_safe():
    assert repair("") == ""
    assert repair("   ") == "   "
    assert repair(None) is None  # type: ignore[arg-type]
