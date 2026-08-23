"""Pure billing analysis (no DB, no I/O) - unit-testable in isolation, like `mapping`.

Two questions the platform could not answer before, both of which are arithmetic over rows the
database already had:

  * **Why is my bill higher this month?** (UC-FAC-02). `billing.invoice_items` carries a
    `charge_type` per line and always has. Nothing ever compared two periods, so the agent could
    read the total aloud and nothing more. `compare_invoices` turns two item lists into a ranked
    list of what actually moved.
  * **I have been billed twice** (UC-FAC-03). Nothing looked for duplicates, so the only possible
    answer was to open a ticket and let a human run the query by hand.

Both are deliberately *read-only and non-committal*. Detection returns a graded signal, never a
verdict: an operator - or a dispute - decides. Two invoices for the same period at the same
amount is close to proof; the same amount a few days apart is a coincidence often enough that
asserting it would make the agent wrong in front of a customer, which is worse than saying
"let me open a claim so a colleague checks".
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal

# A charge line moving by less than this is noise (rounding, proration of a few millimes) and is
# not worth a sentence in a spoken explanation.
MATERIAL_DELTA = Decimal("0.500")

# How many drivers a spoken answer can carry before it stops being an answer and becomes a list.
MAX_DRIVERS = 3

# Two successful payments of the same amount inside this window are worth flagging.
DUPLICATE_PAYMENT_WINDOW_HOURS = 72

# Two invoices of the same amount issued this close together are worth flagging even when their
# periods differ (a re-issue usually lands within days).
DUPLICATE_INVOICE_WINDOW_DAYS = 10

CERTAIN = "certain"
LIKELY = "likely"


def _dec(value) -> Decimal:
    """Coerce a loose amount to Decimal; 0 when absent or unusable."""
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value if value is not None else 0))
    except (ArithmeticError, TypeError, ValueError):
        return Decimal(0)


@dataclass(frozen=True)
class ChargeLine:
    """One `billing.invoice_items` row reduced to what a comparison needs."""

    charge_type: str
    description: str
    amount: Decimal


@dataclass(frozen=True)
class ChargeDelta:
    """How one charge type moved between two periods."""

    charge_type: str
    current: Decimal
    previous: Decimal
    delta: Decimal
    is_new: bool

    @property
    def direction(self) -> str:
        """Which way this charge type moved."""
        if self.delta > 0:
            return "increase"
        if self.delta < 0:
            return "decrease"
        return "unchanged"


@dataclass(frozen=True)
class InvoiceComparison:
    """The answer to "why is it higher", as facts rather than prose."""

    current_total: Decimal
    previous_total: Decimal
    delta: Decimal
    delta_percent: float | None
    drivers: list[ChargeDelta] = field(default_factory=list)
    new_charge_types: list[str] = field(default_factory=list)

    @property
    def direction(self) -> str:
        """Which way the bill moved overall."""
        if self.delta > 0:
            return "increase"
        if self.delta < 0:
            return "decrease"
        return "unchanged"


def fold_by_charge_type(lines: list[ChargeLine]) -> dict[str, Decimal]:
    """Total each charge type. One invoice can carry many lines of the same type."""
    totals: dict[str, Decimal] = {}
    for line in lines:
        key = (line.charge_type or "other").strip() or "other"
        totals[key] = totals.get(key, Decimal(0)) + _dec(line.amount)
    return totals


def compare_invoices(
    current_lines: list[ChargeLine],
    previous_lines: list[ChargeLine],
    *,
    current_total=None,
    previous_total=None,
    material_delta: Decimal = MATERIAL_DELTA,
    max_drivers: int = MAX_DRIVERS,
) -> InvoiceComparison:
    """Explain the movement between two invoices, ranked by what actually drove it.

    Totals default to the sum of the lines, but the caller should pass the invoice totals when it
    has them: an invoice total includes tax and the item lines may not, and quoting a figure the
    customer cannot find on their bill is worse than not explaining at all.
    """
    current_by_type = fold_by_charge_type(current_lines)
    previous_by_type = fold_by_charge_type(previous_lines)

    cur_total = (
        _dec(current_total)
        if current_total is not None
        else sum(current_by_type.values(), Decimal(0))
    )
    prev_total = (
        _dec(previous_total)
        if previous_total is not None
        else sum(previous_by_type.values(), Decimal(0))
    )

    deltas: list[ChargeDelta] = []
    for charge_type in sorted(set(current_by_type) | set(previous_by_type)):
        cur = current_by_type.get(charge_type, Decimal(0))
        prev = previous_by_type.get(charge_type, Decimal(0))
        movement = cur - prev
        if abs(movement) < material_delta:
            continue
        deltas.append(
            ChargeDelta(
                charge_type=charge_type,
                current=cur,
                previous=prev,
                delta=movement,
                is_new=charge_type not in previous_by_type,
            )
        )

    # Rank by absolute impact: the caller wants the reason, not the alphabet.
    deltas.sort(key=lambda d: abs(d.delta), reverse=True)

    percent: float | None = None
    if prev_total > 0:
        percent = round(float((cur_total - prev_total) / prev_total * 100), 1)

    return InvoiceComparison(
        current_total=cur_total,
        previous_total=prev_total,
        delta=cur_total - prev_total,
        delta_percent=percent,
        drivers=deltas[:max_drivers],
        new_charge_types=[d.charge_type for d in deltas if d.is_new],
    )


@dataclass(frozen=True)
class InvoiceRecord:
    """One `billing.invoices` row reduced to what duplicate detection needs."""

    invoice_number: str
    period_start: date | None
    period_end: date | None
    issue_date: date | None
    total_amount: Decimal
    status: str


@dataclass(frozen=True)
class PaymentRecord:
    """One `billing.payments` row reduced to what duplicate detection needs."""

    reference: str
    amount: Decimal
    method: str
    paid_at: datetime | None
    status: str


@dataclass(frozen=True)
class DuplicateSignal:
    """A suspected duplicate: what matched, how strongly, and on what grounds."""

    kind: str            # "invoice" | "payment"
    confidence: str      # CERTAIN | LIKELY
    reason: str          # a stable code, not prose
    amount: Decimal
    references: list[str]


# Only invoices that represent a real claim on the customer can be duplicates of each other; a
# voided or draft invoice is precisely the trace of a correction already made.
_CLAIMING_STATUSES = frozenset({"issued", "overdue", "partial", "paid", "disputed"})


def find_duplicate_invoices(
    invoices: list[InvoiceRecord],
    *,
    window_days: int = DUPLICATE_INVOICE_WINDOW_DAYS,
) -> list[DuplicateSignal]:
    """Flag invoices that look like the same charge issued twice.

    `certain` requires the same billing period AND the same total: that pair cannot both be
    legitimate. `likely` is the same total issued within `window_days` - which a re-issue looks
    like, and so does a customer whose bill simply does not vary.
    """
    live = [inv for inv in invoices if (inv.status or "").lower() in _CLAIMING_STATUSES]
    signals: list[DuplicateSignal] = []
    seen: set[tuple[str, ...]] = set()

    for index, left in enumerate(live):
        for right in live[index + 1:]:
            amount = _dec(left.total_amount)
            if amount <= 0 or amount != _dec(right.total_amount):
                continue

            pair = tuple(sorted((left.invoice_number, right.invoice_number)))
            if pair in seen:
                continue

            same_period = (
                left.period_start is not None
                and left.period_start == right.period_start
                and left.period_end == right.period_end
            )
            if same_period:
                seen.add(pair)
                signals.append(DuplicateSignal(
                    kind="invoice",
                    confidence=CERTAIN,
                    reason="same_period_same_amount",
                    amount=amount,
                    references=list(pair),
                ))
                continue

            if (
                left.issue_date
                and right.issue_date
                and abs((left.issue_date - right.issue_date).days) <= window_days
            ):
                seen.add(pair)
                signals.append(DuplicateSignal(
                    kind="invoice",
                    confidence=LIKELY,
                    reason="same_amount_close_issue_dates",
                    amount=amount,
                    references=list(pair),
                ))

    return signals


def find_duplicate_payments(
    payments: list[PaymentRecord],
    *,
    window_hours: int = DUPLICATE_PAYMENT_WINDOW_HOURS,
) -> list[DuplicateSignal]:
    """Flag successful payments that look like the same money taken twice.

    Same amount, same method, inside the window. This is `likely`, never `certain`: paying the
    same round amount twice in three days is unusual, not impossible.
    """
    settled = [
        payment for payment in payments
        if (payment.status or "").lower() == "succeeded"
        and payment.paid_at is not None
        and _dec(payment.amount) > 0
    ]
    settled.sort(key=lambda payment: payment.paid_at)

    window = timedelta(hours=window_hours)
    signals: list[DuplicateSignal] = []
    seen: set[tuple[str, ...]] = set()

    for index, left in enumerate(settled):
        for right in settled[index + 1:]:
            if right.paid_at - left.paid_at > window:
                break  # sorted by time: everything further along is further out
            if _dec(left.amount) != _dec(right.amount) or left.method != right.method:
                continue
            pair = tuple(sorted((left.reference, right.reference)))
            if pair in seen:
                continue
            seen.add(pair)
            signals.append(DuplicateSignal(
                kind="payment",
                confidence=LIKELY,
                reason="same_amount_same_method_within_window",
                amount=_dec(left.amount),
                references=list(pair),
            ))

    return signals
