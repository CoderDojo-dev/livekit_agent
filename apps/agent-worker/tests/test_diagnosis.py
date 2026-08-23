"""Offline tests for the pure cause ranking (no LiveKit, no network).

What is asserted here is mostly ORDER and RESTRAINT: that a line fault silences everything below
it, that a partial outage is never stated as a fact, and that the SIM path does not offer a
top-up for a symptom credit cannot cause. A ranker that returns every candidate at equal
confidence is the facade this replaced, wearing a list.
"""
from __future__ import annotations

from tools import diagnosis


def _signals(**over) -> dict:
    """A healthy prepaid line: in service, with credit and data."""
    base = {
        "line_status": "ACTIVE",
        "plan_type": "PREPAID",
        "roaming_enabled": False,
        "credit": 12.5,
        "credit_currency": "TND",
        "data_remaining_mb": 2048,
        "credit_exhausted": False,
        "data_exhausted": False,
        "outstanding_amount": 0.0,
        "sim_order_status": None,
        "pending_provisioning": None,
    }
    base.update(over)
    return base


def _outage(coverage: str = "full") -> dict:
    return {"incident_found": True, "coverage": coverage, "description": "fibre cut in Ariana"}


def _codes(causes) -> list[str]:
    return [cause.code for cause in causes]


# --- line state silences everything below it ---
def test_blocked_line_is_the_only_answer() -> None:
    causes = diagnosis.rank_connectivity_causes(
        _signals(line_status="BLOCKED", data_exhausted=True), _outage()
    )
    assert _codes(causes) == ["LINE_BLOCKED"]
    assert causes[0].remedy == diagnosis.REMEDY_UNBLOCK_SIM


def test_terminated_line_escalates_rather_than_offering_a_fix() -> None:
    causes = diagnosis.rank_connectivity_causes(_signals(line_status="TERMINATED"))
    assert causes[0].code == "LINE_TERMINATED"
    assert causes[0].remedy == diagnosis.REMEDY_ESCALATE


def test_pending_activation_offers_activation() -> None:
    causes = diagnosis.rank_connectivity_causes(_signals(line_status="PENDING_ACTIVATION"))
    assert causes[0].remedy == diagnosis.REMEDY_ACTIVATE_LINE


def test_suspended_line_is_routed_to_settlement_not_unblock() -> None:
    causes = diagnosis.rank_connectivity_causes(_signals(line_status="SUSPENDED"))
    assert causes[0].remedy == diagnosis.REMEDY_REACTIVATE


# --- network ---
def test_full_outage_is_certain_and_leads() -> None:
    causes = diagnosis.rank_connectivity_causes(_signals(), _outage("full"))
    assert causes[0].code == "NETWORK_OUTAGE"
    assert causes[0].confidence == diagnosis.CERTAIN


def test_partial_outage_is_never_stated_as_certain() -> None:
    # An incident somewhere in the caller's governorate is not an incident at their address.
    causes = diagnosis.rank_connectivity_causes(_signals(), _outage("partial"))
    outage = next(c for c in causes if c.code == "NETWORK_OUTAGE_PARTIAL")
    assert outage.confidence == diagnosis.LIKELY


def test_no_incident_contributes_no_cause() -> None:
    causes = diagnosis.rank_connectivity_causes(_signals(), {"incident_found": False})
    assert not any("OUTAGE" in code for code in _codes(causes))


def test_unreachable_nms_contributes_no_cause() -> None:
    # None means "we could not check", which must never become "the network is fine" NOR a
    # fabricated outage.
    causes = diagnosis.rank_connectivity_causes(_signals(), None)
    assert not any("OUTAGE" in code for code in _codes(causes))


# --- balance ---
def test_exhausted_data_is_a_certain_cause() -> None:
    causes = diagnosis.rank_connectivity_causes(_signals(data_exhausted=True,
                                                        data_remaining_mb=2))
    assert causes[0].code == "DATA_EXHAUSTED"
    assert causes[0].remedy == diagnosis.REMEDY_BUY_DATA


def test_exhausted_credit_offers_a_top_up() -> None:
    causes = diagnosis.rank_connectivity_causes(_signals(credit_exhausted=True, credit=0.02))
    assert any(c.remedy == diagnosis.REMEDY_TOP_UP for c in causes)


def test_healthy_prepaid_line_reports_no_balance_cause() -> None:
    causes = diagnosis.rank_connectivity_causes(_signals())
    assert not any("EXHAUSTED" in code for code in _codes(causes))


# --- roaming ---
def test_roaming_off_only_matters_when_the_caller_says_they_are_abroad() -> None:
    at_home = diagnosis.rank_connectivity_causes(_signals(roaming_enabled=False))
    assert "ROAMING_DISABLED" not in _codes(at_home)

    away = diagnosis.rank_connectivity_causes(_signals(roaming_enabled=False), abroad=True)
    assert "ROAMING_DISABLED" in _codes(away)


def test_roaming_already_on_abroad_is_not_a_cause() -> None:
    causes = diagnosis.rank_connectivity_causes(_signals(roaming_enabled=True), abroad=True)
    assert "ROAMING_DISABLED" not in _codes(causes)


# --- work in flight ---
def test_sim_in_the_post_explains_the_symptom() -> None:
    causes = diagnosis.rank_connectivity_causes(_signals(sim_order_status="shipped"))
    assert "SIM_REPLACEMENT_IN_FLIGHT" in _codes(causes)


def test_pending_provisioning_is_only_possible() -> None:
    causes = diagnosis.rank_connectivity_causes(_signals(pending_provisioning="CHANGE_PLAN"))
    cause = next(c for c in causes if c.code == "PROVISIONING_IN_PROGRESS")
    assert cause.confidence == diagnosis.POSSIBLE


# --- fallback ---
def test_a_clean_account_falls_back_to_the_equipment() -> None:
    causes = diagnosis.rank_connectivity_causes(_signals(), {"incident_found": False})
    assert _codes(causes) == ["EQUIPMENT_OR_DEVICE"]
    assert causes[0].confidence == diagnosis.POSSIBLE


def test_ranking_puts_certain_before_possible() -> None:
    causes = diagnosis.rank_connectivity_causes(
        _signals(data_exhausted=True, pending_provisioning="CHANGE_PLAN")
    )
    confidences = [diagnosis._RANK[c.confidence] for c in causes]
    assert confidences == sorted(confidences)


def test_primary_is_the_first_cause() -> None:
    causes = diagnosis.rank_connectivity_causes(_signals(line_status="BLOCKED"))
    assert diagnosis.primary(causes).code == "LINE_BLOCKED"
    assert diagnosis.primary([]) is None


# --- UC-SUP-04: SIM not recognized is a different question ---
def test_sim_path_never_offers_a_top_up() -> None:
    # An empty prepaid account still registers on the network. Offering credit here would send
    # the caller to buy something that cannot fix their symptom.
    causes = diagnosis.rank_sim_causes(_signals(credit_exhausted=True, data_exhausted=True))
    assert not any(c.remedy == diagnosis.REMEDY_TOP_UP for c in causes)
    assert not any("EXHAUSTED" in code for code in _codes(causes))


def test_sim_path_leads_with_a_blocked_line() -> None:
    causes = diagnosis.rank_sim_causes(_signals(line_status="BLOCKED"))
    assert _codes(causes) == ["LINE_BLOCKED"]


def test_sim_path_flags_a_replacement_in_flight() -> None:
    causes = diagnosis.rank_sim_causes(_signals(sim_order_status="requested"))
    assert causes[0].code == "SIM_REPLACEMENT_IN_FLIGHT"


def test_sim_path_downgrades_a_full_outage_to_likely() -> None:
    # A total outage can present as "no service", but it is not the first thing to suspect when
    # the handset says the SIM itself is not recognized.
    causes = diagnosis.rank_sim_causes(_signals(), _outage("full"))
    outage = next(c for c in causes if c.code == "NETWORK_OUTAGE")
    assert outage.confidence == diagnosis.LIKELY


def test_sim_path_falls_back_to_seating_and_handset() -> None:
    causes = diagnosis.rank_sim_causes(_signals())
    assert _codes(causes) == ["SIM_SEATING_OR_DEVICE"]
    assert causes[0].remedy == diagnosis.REMEDY_CHECK_SIM_SEATING
