"""Offline tests for the pure projection mapping (no DB). The DB writes are integration-tested."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from execution_service.projections import (
    build_installment_schedule,
    deferral_probe_keys,
    installment_amount,
    projection_kind,
    sim_case_action,
)


def test_projection_kind() -> None:
    assert projection_kind("EXECUTE_PAYMENT") == "payment"
    assert projection_kind("PAYMENT_DEFERRAL") == "payment_plan"
    assert projection_kind("TOP_UP") == "recharge"
    assert projection_kind("UNBLOCK_SIM") == "sim_case"
    assert projection_kind("REACTIVATE_SIM") == "sim_case"
    assert projection_kind("CHANGE_PLAN") == "provisioning"
    assert projection_kind("ACTIVATE_ROAMING") == "provisioning"
    assert projection_kind("SEND_SMS") is None


def test_sim_case_action() -> None:
    assert sim_case_action("UNBLOCK_SIM") == "UNBLOCK"
    assert sim_case_action("REACTIVATE_SIM") == "REACTIVATE"
    assert sim_case_action("EXECUTE_PAYMENT") is None


def test_installment_amount() -> None:
    assert installment_amount(120, 3) == 40.0
    assert installment_amount(73.9, 1) == 73.9
    assert installment_amount(100, 0) == 100.0  # guarded to >=1 installment


def test_deferral_probe_keys() -> None:
    """Both key forms the billing system may have used for a deferral."""
    assert deferral_probe_keys("abc") == ("abc", "DEFERRAL::abc")


# --- UC-FAC-05: the dated schedule, not just the per-month figure ---
def test_schedule_dates_forward_one_cycle_at_a_time() -> None:
    schedule = build_installment_schedule(Decimal("90.00"), 3, date(2026, 9, 1))
    assert [row[0] for row in schedule] == [1, 2, 3]
    assert [row[1] for row in schedule] == [
        date(2026, 9, 1), date(2026, 10, 1), date(2026, 10, 31),
    ]
    assert [row[2] for row in schedule] == [Decimal("30.00")] * 3


def test_schedule_remainder_lands_on_the_first_installment() -> None:
    amounts = [row[2] for row in build_installment_schedule(Decimal("100.00"), 3, date(2026, 9, 1))]
    assert amounts == [Decimal("33.34"), Decimal("33.33"), Decimal("33.33")]
    # The plan must close out exactly: the customer finishes owing nothing, and no final
    # one-millime line that reads as a bug to the person paying it.
    assert sum(amounts) == Decimal("100.00")


def test_schedule_of_one_is_the_whole_amount() -> None:
    # A pure deferral is a one-row schedule, not an absent one: "when do I pay" still has
    # an answer.
    assert build_installment_schedule(Decimal("42.50"), 1, date(2026, 9, 1)) == [
        (1, date(2026, 9, 1), Decimal("42.50"))
    ]


def test_schedule_coerces_a_nonsense_count_to_one() -> None:
    assert len(build_installment_schedule(Decimal("42.50"), 0, date(2026, 9, 1))) == 1


def test_schedule_of_a_missing_total_is_zero_not_a_crash() -> None:
    schedule = build_installment_schedule(None, 2, date(2026, 9, 1))
    assert [row[2] for row in schedule] == [Decimal("0.00"), Decimal("0.00")]


def test_schedule_agrees_with_the_stored_per_installment_figure() -> None:
    # payment_plans.installment_amount and the schedule are written in the same transaction;
    # if they disagreed, the plan summary and the plan detail would contradict each other.
    total, count = Decimal("90.00"), 3
    schedule = build_installment_schedule(total, count, date(2026, 9, 1))
    assert float(schedule[1][2]) == installment_amount(total, count)
