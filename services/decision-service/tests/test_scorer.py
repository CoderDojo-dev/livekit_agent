"""Offline tests for the decision scorer.

The scorer sits in front of the safety core, so the properties that matter are: it is
deterministic, it never scores an unknown action highly, and its rationale names the fact that
actually carried the decision rather than a sentence any input could have produced.
"""
from __future__ import annotations

from decision_service.scorer import (
    BASE_CONFIDENCE,
    KNOWN_ACTIONS,
    REQUIRED_ENTITIES,
    missing_entities,
    recommend,
)


def _complete(action: str, **over) -> dict:
    """A context in which ``action`` is fully specified for a verified caller."""
    context = {"identity_verified": True}
    for name in REQUIRED_ENTITIES.get(action, ()):
        context[name] = {"enable": True}.get(name, 1 if name == "requested_days" else "x")
    context.update(over)
    return context


def test_complete_known_action_scores_high() -> None:
    decision = recommend("PAYMENT_DEFERRAL", _complete("PAYMENT_DEFERRAL"))
    assert decision.confidence == BASE_CONFIDENCE
    assert decision.factors == []


def test_unknown_action_scores_low() -> None:
    decision = recommend("DO_SOMETHING_WEIRD", {})
    assert decision.confidence < 0.5
    assert "not in the action catalogue" in decision.rationale


def test_missing_identity_lowers_confidence() -> None:
    decision = recommend("PAYMENT_DEFERRAL", _complete("PAYMENT_DEFERRAL", identity_verified=False))
    assert decision.confidence < 0.7
    assert any(f.code == "IDENTITY_UNVERIFIED" for f in decision.factors)


def test_scoring_is_deterministic() -> None:
    context = _complete("TOP_UP", identity_verified=False)
    assert recommend("TOP_UP", context) == recommend("TOP_UP", context)


# --- entity completeness: the structured-entity contract ---
def test_a_payment_without_an_amount_is_under_specified() -> None:
    # The honest failure is "we did not capture the amount", not a policy refusal that would
    # describe the problem as something else entirely.
    decision = recommend("EXECUTE_PAYMENT", {"identity_verified": True})
    assert decision.confidence < BASE_CONFIDENCE
    assert any(f.code == "ENTITIES_MISSING" for f in decision.factors)
    assert "amount" in decision.rationale


def test_every_catalogued_action_declares_its_entity_contract() -> None:
    # A new action added to the catalogue without an entry here would silently score as complete.
    assert set(REQUIRED_ENTITIES) == set(KNOWN_ACTIONS)


def test_false_and_zero_are_answers_not_absences() -> None:
    # "roaming off" and "zero" are captured values; treating them as missing would score a
    # perfectly specified request down.
    assert missing_entities("ACTIVATE_ROAMING", {"enable": False}) == []
    assert missing_entities("TOP_UP", {"amount": 0}) == []


def test_blank_string_counts_as_missing() -> None:
    assert missing_entities("CHANGE_PLAN", {"plan_code": "   "}) == ["plan_code"]


def test_none_counts_as_missing() -> None:
    assert missing_entities("OPEN_DISPUTE", {"reason_code": None}) == ["reason_code"]


# --- other factors ---
def test_fraud_flag_dominates_the_score() -> None:
    decision = recommend("TOP_UP", _complete("TOP_UP", fraud_suspected=True))
    assert decision.confidence < 0.55
    assert any(f.code == "FRAUD_FLAG" for f in decision.factors)


def test_penalties_accumulate() -> None:
    one = recommend("TOP_UP", _complete("TOP_UP", identity_verified=False))
    both = recommend("TOP_UP", _complete("TOP_UP", identity_verified=False, frustration=True))
    assert both.confidence < one.confidence


def test_clarification_struggle_is_scored() -> None:
    decision = recommend("TOP_UP", _complete("TOP_UP", clarification_attempts=3))
    assert any(f.code == "CLARIFICATION_STRUGGLE" for f in decision.factors)


def test_vip_is_recorded_but_never_moves_the_score() -> None:
    # A fairness property, asserted rather than assumed: VIP status must not buy confidence.
    plain = recommend("TOP_UP", _complete("TOP_UP"))
    vip = recommend("TOP_UP", _complete("TOP_UP", is_vip=True))
    assert vip.confidence == plain.confidence
    assert any(f.code == "VIP" and f.effect == 0.0 for f in vip.factors)


def test_confidence_never_goes_negative() -> None:
    decision = recommend("EXECUTE_PAYMENT", {
        "identity_verified": False, "fraud_suspected": True,
        "frustration": True, "clarification_attempts": 5,
    })
    assert decision.confidence == 0.0


def test_rationale_names_every_adverse_fact() -> None:
    decision = recommend("CHANGE_PLAN", {"identity_verified": False, "fraud_suspected": True})
    assert "identity is not verified" in decision.rationale
    assert "plan_code" in decision.rationale
    assert "fraud flag" in decision.rationale


def test_the_two_new_actions_are_catalogued() -> None:
    for action in ("OPEN_DISPUTE", "ACTIVATE_LINE"):
        assert recommend(action, _complete(action)).confidence == BASE_CONFIDENCE
