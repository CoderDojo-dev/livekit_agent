"""Offline unit tests for the pure billing analysis (no DB), alongside `test_mapping`.

The interesting assertions here are the *negative* ones: what the analysis refuses to call a
duplicate, and what movement it refuses to call a driver. A detector that flags everything is the
same as no detector, except it also makes the agent wrong out loud.
"""
from __future__ import annotations

import datetime
from decimal import Decimal

from context_service import billing_analysis as ba


def _line(charge_type: str, amount: str, description: str = "x") -> ba.ChargeLine:
    return ba.ChargeLine(charge_type=charge_type, description=description, amount=Decimal(amount))


def _invoice(
    number: str,
    total: str,
    *,
    period: tuple[str, str] = ("2026-07-01", "2026-07-31"),
    issued: str = "2026-08-01",
    status: str = "issued",
) -> ba.InvoiceRecord:
    return ba.InvoiceRecord(
        invoice_number=number,
        period_start=datetime.date.fromisoformat(period[0]),
        period_end=datetime.date.fromisoformat(period[1]),
        issue_date=datetime.date.fromisoformat(issued),
        total_amount=Decimal(total),
        status=status,
    )


def _payment(reference: str, amount: str, when: str, *, method: str = "card",
             status: str = "succeeded") -> ba.PaymentRecord:
    return ba.PaymentRecord(
        reference=reference,
        amount=Decimal(amount),
        method=method,
        paid_at=datetime.datetime.fromisoformat(when),
        status=status,
    )


# --- UC-FAC-02: comparison ---
def test_fold_sums_repeated_charge_types() -> None:
    folded = ba.fold_by_charge_type([_line("data", "10.000"), _line("data", "5.000")])
    assert folded == {"data": Decimal("15.000")}


def test_blank_charge_type_folds_into_other() -> None:
    assert ba.fold_by_charge_type([_line("  ", "3.000")]) == {"other": Decimal("3.000")}


def test_comparison_ranks_drivers_by_absolute_impact() -> None:
    current = [_line("data", "40.000"), _line("voice", "12.000"), _line("subscription", "30.000")]
    previous = [_line("data", "10.000"), _line("voice", "10.000"), _line("subscription", "30.000")]

    result = ba.compare_invoices(current, previous)

    assert result.direction == "increase"
    assert result.delta == Decimal("32.000")
    # data moved 30, voice moved 2; subscription did not move at all and must not appear.
    assert [d.charge_type for d in result.drivers] == ["data", "voice"]
    assert result.drivers[0].delta == Decimal("30.000")


def test_comparison_ignores_immaterial_movement() -> None:
    result = ba.compare_invoices([_line("data", "10.100")], [_line("data", "10.000")])
    assert result.drivers == []  # 0.100 TND is rounding, not an explanation


def test_comparison_flags_a_brand_new_charge_type() -> None:
    result = ba.compare_invoices(
        [_line("subscription", "30.000"), _line("roaming", "22.000")],
        [_line("subscription", "30.000")],
    )
    assert result.new_charge_types == ["roaming"]
    assert result.drivers[0].is_new is True


def test_comparison_prefers_supplied_invoice_totals_over_line_sums() -> None:
    # Item lines are pre-tax; the invoice total is what the customer can actually read.
    result = ba.compare_invoices(
        [_line("subscription", "30.000")],
        [_line("subscription", "30.000")],
        current_total=Decimal("35.700"),
        previous_total=Decimal("35.700"),
    )
    assert result.current_total == Decimal("35.700")
    assert result.delta == Decimal("0")
    assert result.direction == "unchanged"


def test_comparison_percent_is_none_without_a_previous_total() -> None:
    result = ba.compare_invoices([_line("data", "10.000")], [])
    assert result.delta_percent is None  # no division by zero, no fabricated "+100%"


def test_comparison_percent_when_previous_exists() -> None:
    result = ba.compare_invoices([_line("data", "20.000")], [_line("data", "10.000")])
    assert result.delta_percent == 100.0


def test_comparison_handles_a_decrease() -> None:
    result = ba.compare_invoices([_line("data", "5.000")], [_line("data", "25.000")])
    assert result.direction == "decrease"
    assert result.drivers[0].direction == "decrease"


# --- UC-FAC-03: duplicate detection ---
def test_same_period_same_amount_is_certain() -> None:
    signals = ba.find_duplicate_invoices([_invoice("F1", "80.000"), _invoice("F2", "80.000")])
    assert len(signals) == 1
    assert signals[0].confidence == ba.CERTAIN
    assert signals[0].references == ["F1", "F2"]


def test_same_amount_different_period_close_dates_is_only_likely() -> None:
    signals = ba.find_duplicate_invoices([
        _invoice("F1", "80.000", period=("2026-06-01", "2026-06-30"), issued="2026-07-01"),
        _invoice("F2", "80.000", period=("2026-07-01", "2026-07-31"), issued="2026-07-05"),
    ])
    assert [s.confidence for s in signals] == [ba.LIKELY]


def test_identical_monthly_bill_far_apart_is_not_a_duplicate() -> None:
    # The common case: a flat subscription billed the same every month. Flagging this would make
    # the agent accuse the operator of double billing on every single steady account.
    signals = ba.find_duplicate_invoices([
        _invoice("F1", "80.000", period=("2026-06-01", "2026-06-30"), issued="2026-07-01"),
        _invoice("F2", "80.000", period=("2026-07-01", "2026-07-31"), issued="2026-08-01"),
    ])
    assert signals == []


def test_voided_invoice_is_never_a_duplicate() -> None:
    # A void row is the trace of a correction that already happened.
    signals = ba.find_duplicate_invoices([
        _invoice("F1", "80.000"),
        _invoice("F2", "80.000", status="void"),
    ])
    assert signals == []


def test_zero_amount_invoices_are_ignored() -> None:
    assert ba.find_duplicate_invoices([_invoice("F1", "0"), _invoice("F2", "0")]) == []


def test_duplicate_payments_within_window() -> None:
    signals = ba.find_duplicate_payments([
        _payment("P1", "80.000", "2026-08-01T10:00:00"),
        _payment("P2", "80.000", "2026-08-01T10:04:00"),
    ])
    assert len(signals) == 1
    assert signals[0].confidence == ba.LIKELY
    assert signals[0].amount == Decimal("80.000")


def test_payments_outside_the_window_are_not_duplicates() -> None:
    signals = ba.find_duplicate_payments([
        _payment("P1", "80.000", "2026-08-01T10:00:00"),
        _payment("P2", "80.000", "2026-08-10T10:00:00"),
    ])
    assert signals == []


def test_different_method_is_not_a_duplicate_payment() -> None:
    signals = ba.find_duplicate_payments([
        _payment("P1", "80.000", "2026-08-01T10:00:00", method="card"),
        _payment("P2", "80.000", "2026-08-01T10:05:00", method="wallet"),
    ])
    assert signals == []


def test_failed_payments_are_ignored() -> None:
    signals = ba.find_duplicate_payments([
        _payment("P1", "80.000", "2026-08-01T10:00:00"),
        _payment("P2", "80.000", "2026-08-01T10:05:00", status="failed"),
    ])
    assert signals == []


def test_three_identical_payments_report_every_pair_once() -> None:
    signals = ba.find_duplicate_payments([
        _payment("P1", "10.000", "2026-08-01T10:00:00"),
        _payment("P2", "10.000", "2026-08-01T10:01:00"),
        _payment("P3", "10.000", "2026-08-01T10:02:00"),
    ])
    assert sorted(tuple(s.references) for s in signals) == [
        ("P1", "P2"), ("P1", "P3"), ("P2", "P3"),
    ]
