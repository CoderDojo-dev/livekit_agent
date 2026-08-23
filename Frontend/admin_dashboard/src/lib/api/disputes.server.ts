/**
 * disputes.server.ts — billing claims (UC-FAC-06 / UC-FAC-07).
 *
 * A claim is not a ticket. It carries the contested amount, a coded reason and a deadline, which
 * is why it has its own table and its own screen rather than a category on `ticketing.tickets`.
 *
 * `requireRole("superviseur")` is the real boundary: server functions are reachable independently
 * of the routes that call them, so gating the sidebar entry alone would gate nothing.
 */

import { createServerFn } from "@tanstack/react-start";
import { z } from "zod";
import { requireRole } from "@/lib/api/middleware";
import { businessApi } from "@/lib/api/business-api";

/** Exactly what business_api.disputes._row serialises. */
export type Dispute = {
  reference: string;
  status: DisputeStatus;
  reason_code: DisputeReason;
  disputed_amount: number;
  currency_code: string;
  description: string | null;
  invoice_number: string | null;
  sla_due_at: string | null;
  created_at: string | null;
  resolved_at: string | null;
  resolved_by: string | null;
  resolution_note: string | null;
  opened_via: "agent" | "advisor" | "portal";
  ticket_id: string | null;
  customer_id: string;
  customer_name: string | null;
  is_open: boolean;
  /** Open AND past its deadline. Never true for an answered claim — see business_api.disputes. */
  is_overdue: boolean;
};

export const DISPUTE_STATUSES = [
  "open",
  "under_review",
  "awaiting_customer",
  "resolved_accepted",
  "resolved_rejected",
  "cancelled",
] as const;
export type DisputeStatus = (typeof DISPUTE_STATUSES)[number];

export const DISPUTE_REASONS = [
  "amount_incorrect",
  "service_not_rendered",
  "double_billing",
  "unrecognized_charge",
  "payment_not_credited",
  "other",
] as const;
export type DisputeReason = (typeof DISPUTE_REASONS)[number];

export type DisputeList = {
  total: number;
  limit: number;
  offset: number;
  items: Dispute[];
  counts: { open: number; closed: number; overdue: number };
};

/** "open" and "closed" are backend shortcuts for a set of statuses, not column values. */
export const disputeScope = z.enum(["open", "closed", "all"]);
export type DisputeScope = z.infer<typeof disputeScope>;

const ListInput = z.object({
  scope: disputeScope.default("open"),
  search: z.string().max(120).default(""),
  limit: z.number().int().min(1).max(50).default(25),
  offset: z.number().int().min(0).default(0),
});

export const listDisputes = createServerFn({ method: "GET" })
  .middleware([requireRole("superviseur")])
  .inputValidator((data: unknown) => ListInput.parse(data))
  .handler(async ({ data, context }) =>
    businessApi<DisputeList>("/api/v1/disputes", {
      method: "GET",
      query: {
        // "all" is our sentinel for "no filter"; the backend takes an empty string for that.
        status: data.scope === "all" ? "" : data.scope,
        search: data.search,
        limit: String(data.limit),
        offset: String(data.offset),
      },
      role: context.session.role,
    }),
  );

const UpdateInput = z.object({
  reference: z.string().min(1),
  status: z.enum(DISPUTE_STATUSES),
  /**
   * Required by the backend when closing. Not enforced here as a conditional schema: the rule
   * lives in one place (business_api.disputes.update_dispute) and duplicating it in the client
   * is how the two drift apart.
   */
  note: z.string().max(1000).optional(),
});

export const updateDispute = createServerFn({ method: "POST" })
  .middleware([requireRole("superviseur")])
  .inputValidator((data: unknown) => UpdateInput.parse(data))
  .handler(async ({ data, context }) =>
    businessApi<Dispute>(`/api/v1/disputes/${encodeURIComponent(data.reference)}`, {
      method: "PATCH",
      body: { status: data.status, note: data.note ?? null },
      role: context.session.role,
    }),
  );
