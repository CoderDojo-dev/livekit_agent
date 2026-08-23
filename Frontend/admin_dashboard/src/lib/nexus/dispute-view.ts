// Billing claims (UC-FAC-06 / UC-FAC-07). Pure functions, no JSX, no network.
import type { Dispute, DisputeReason, DisputeStatus } from "@/lib/api/disputes.server";

/**
 * dispute status -> canonical status.ts key.
 *
 * The two terminal outcomes map to DIFFERENT chips on purpose. "Upheld" and "not upheld" are
 * opposite answers to the customer, and a screen that renders both as one grey "closed" makes an
 * operator open the row to find out which decision was taken.
 *
 * Unknown values fall back to "open" so a StatusChip never renders empty (it returns null for an
 * unmapped key, which would silently drop the chip).
 */
const STATUS_KEY: Record<DisputeStatus, string> = {
  open: "open",
  under_review: "in_progress",
  awaiting_customer: "pending",
  resolved_accepted: "resolved",
  resolved_rejected: "closed",
  cancelled: "inactive",
};

export function disputeStatusKey(status: string): string {
  return STATUS_KEY[status as DisputeStatus] ?? "open";
}

/** Terminal statuses, mirroring business_api.disputes.TERMINAL_STATUSES. */
export function isClosed(dispute: Dispute): boolean {
  return !dispute.is_open;
}

const REASON_LABEL: Record<DisputeReason, string> = {
  amount_incorrect: "Amount incorrect",
  service_not_rendered: "Service not rendered",
  double_billing: "Double billing",
  unrecognized_charge: "Unrecognised charge",
  payment_not_credited: "Payment not credited",
  other: "Other",
};

/** The reason_code CHECK constraint; an unknown value is humanised, never invented. */
export function reasonLabel(reason: string): string {
  return REASON_LABEL[reason as DisputeReason] ?? reason.replace(/[_-]+/g, " ").trim();
}

const STATUS_LABEL: Record<DisputeStatus, string> = {
  open: "Open",
  under_review: "Under review",
  awaiting_customer: "Awaiting customer",
  resolved_accepted: "Upheld",
  resolved_rejected: "Not upheld",
  cancelled: "Withdrawn",
};

export function statusLabel(status: string): string {
  return STATUS_LABEL[status as DisputeStatus] ?? status.replace(/[_-]+/g, " ").trim();
}

/**
 * The transitions an operator may make FROM a given state.
 *
 * Derived rather than listed per-state so the rule stays one sentence: a closed claim accepts
 * nothing (the backend refuses it too, and this stops the UI offering an action that will 400),
 * and an open one can move to any other state except itself.
 */
export function allowedTransitions(dispute: Dispute): DisputeStatus[] {
  if (isClosed(dispute)) return [];
  const all: DisputeStatus[] = [
    "under_review",
    "awaiting_customer",
    "resolved_accepted",
    "resolved_rejected",
    "cancelled",
  ];
  return all.filter((status) => status !== dispute.status);
}

/** Terminal transitions require a resolution note; the backend enforces it, this pre-empts it. */
export function requiresNote(status: DisputeStatus): boolean {
  return status === "resolved_accepted" || status === "resolved_rejected" || status === "cancelled";
}

/**
 * How long is left on the claim's SLA, as a short human phrase.
 *
 * Returns null when there is nothing honest to say: no deadline recorded, or the claim is already
 * answered — a countdown on a decided claim is history dressed as urgency.
 */
export function slaRemaining(dispute: Dispute, now: Date = new Date()): string | null {
  if (!dispute.sla_due_at || isClosed(dispute)) return null;
  const due = new Date(dispute.sla_due_at);
  if (Number.isNaN(due.getTime())) return null;

  const hours = Math.round((due.getTime() - now.getTime()) / 3_600_000);
  if (hours < 0) {
    const late = Math.abs(hours);
    return late >= 48 ? `${Math.round(late / 24)}d overdue` : `${late}h overdue`;
  }
  if (hours >= 48) return `${Math.round(hours / 24)}d left`;
  return `${hours}h left`;
}

/** Client-side filter over the loaded page: reference, customer, reason, invoice, description. */
export function disputeMatches(dispute: Dispute, query: string): boolean {
  const needle = query.trim().toLowerCase();
  if (!needle) return true;
  return [
    dispute.reference,
    dispute.customer_name,
    dispute.invoice_number,
    dispute.description,
    reasonLabel(dispute.reason_code),
    statusLabel(dispute.status),
  ]
    .filter((value): value is string => Boolean(value))
    .some((value) => value.toLowerCase().includes(needle));
}
