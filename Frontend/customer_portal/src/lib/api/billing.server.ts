import { createServerFn } from "@tanstack/react-start";
import { z } from "zod";
import { businessApi } from "./business-api";
import { authedMiddleware } from "./middleware";
import type { Paged } from "./activity.server";

export type BillingAccount = {
  account_number: string;
  account_type: "postpaid" | "hybrid";
  billing_cycle_day: number | null;
  currency_code: string;
  status: string;
};

export type InvoiceItem = {
  invoice_number: string;
  account_number: string | null;
  period_start: string | null;
  period_end: string | null;
  issue_date: string | null;
  due_date: string | null;
  subtotal: number | null;
  tax_amount: number | null;
  total_amount: number | null;
  outstanding_amount: number | null;
  currency_code: string;
  status: "draft" | "issued" | "paid" | "partial" | "overdue" | "disputed" | "void";
};

export type PaymentItem = {
  amount: number | null;
  currency_code: string;
  method: string | null;
  status: string;
  paid_at: string | null;
  invoice_number: string | null;
};

/** billing.disputes — a claim about money, tracked with its own status and deadline. */
export type DisputeItem = {
  reference: string;
  status:
    | "open"
    | "under_review"
    | "awaiting_customer"
    | "resolved_accepted"
    | "resolved_rejected"
    | "cancelled";
  reason_code:
    | "amount_incorrect"
    | "service_not_rendered"
    | "double_billing"
    | "unrecognized_charge"
    | "payment_not_credited"
    | "other";
  disputed_amount: number | null;
  currency_code: string;
  invoice_number: string | null;
  sla_due_at: string | null;
  created_at: string | null;
  resolution_note: string | null;
  is_open: boolean;
};

export type InstallmentItem = {
  sequence: number;
  due_date: string | null;
  amount: number | null;
  paid_amount: number | null;
  status: "pending" | "paid" | "partial" | "overdue" | "cancelled";
};

export type PaymentPlanPayload = {
  total_amount: number | null;
  installment_count: number;
  installment_amount: number | null;
  status: string;
  /**
   * False for a plan granted before the schedule table existed. Rendering that as
   * "nothing left to pay" would tell someone mid-plan they owe nothing, so the screen
   * says it cannot see the dates instead.
   */
  schedule_available: boolean;
  remaining_count: number;
  remaining_amount: number;
  next_due_date: string | null;
  installments: InstallmentItem[];
};

export type BillingPayload = {
  accounts: BillingAccount[];
  total_outstanding: number;
  /** Earliest unpaid due date across every account invoice - not the page. */
  next_due_date: string | null;
  currency_code: string;
  /** Paged: the account figures above are whole-account and do not follow it. */
  invoices: Paged<InvoiceItem>;
  payments: PaymentItem[];
  /** Claims about money, newest first. Open and closed alike — status carries the difference. */
  disputes: DisputeItem[];
  /** The one active plan, or null. */
  plan: PaymentPlanPayload | null;
};

export type BalanceItem = {
  msisdn: string | null;
  balance_type: "main" | "data" | "voice" | "sms";
  value: number | null;
  unit: "TND" | "GB" | "MB" | "MIN" | "SMS";
  expires_on: string | null;
  status: "active" | "expired" | "suspended";
};

export type RechargeItem = {
  msisdn: string | null;
  amount: number | null;
  bonus_amount: number | null;
  channel: "app" | "web" | "ussd" | "scratch_card" | "agent";
  status: "pending" | "completed" | "failed";
  created_at: string | null;
};

export type BalancePayload = { balances: BalanceItem[]; recharges: RechargeItem[] };

export const fetchBilling = createServerFn({ method: "GET" })
  .middleware([authedMiddleware])
  .validator(
    z.object({
      limit: z.number().int().min(1).max(50).default(20),
      offset: z.number().int().min(0).default(0),
    }),
  )
  .handler(({ data }) =>
    businessApi<BillingPayload>(`/api/v1/me/billing?limit=${data.limit}&offset=${data.offset}`, {}),
  );

export const fetchBalance = createServerFn({ method: "GET" })
  .middleware([authedMiddleware])
  .handler(() => businessApi<BalancePayload>("/api/v1/me/balance", {}));
