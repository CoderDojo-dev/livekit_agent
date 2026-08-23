import { describe, expect, it } from "vitest";
import type { Dispute } from "@/lib/api/disputes.server";
import {
  allowedTransitions,
  disputeMatches,
  disputeStatusKey,
  isClosed,
  reasonLabel,
  requiresNote,
  slaRemaining,
  statusLabel,
} from "./dispute-view";

function dispute(over: Partial<Dispute> = {}): Dispute {
  return {
    reference: "REC-2026-000078",
    status: "under_review",
    reason_code: "double_billing",
    disputed_amount: 73.29,
    currency_code: "TND",
    description: "Deux factures reçues pour le mois de juin.",
    invoice_number: "INV-2026-06-100079",
    sla_due_at: "2026-08-25T12:00:00Z",
    created_at: "2026-08-22T12:00:00Z",
    resolved_at: null,
    resolved_by: null,
    resolution_note: null,
    opened_via: "agent",
    ticket_id: null,
    customer_id: "4186d43e-2bf1-48df-ba4e-26816a4771d4",
    customer_name: "Karim Gharbi",
    is_open: true,
    is_overdue: false,
    ...over,
  };
}

describe("disputeStatusKey", () => {
  it("gives the two terminal outcomes different chips", () => {
    // "Upheld" and "not upheld" are opposite answers; one grey "closed" for both would force an
    // operator to open the row to learn which decision was taken.
    expect(disputeStatusKey("resolved_accepted")).not.toBe(disputeStatusKey("resolved_rejected"));
  });

  it("maps every declared status to a chip the truth table knows", () => {
    for (const status of [
      "open",
      "under_review",
      "awaiting_customer",
      "resolved_accepted",
      "resolved_rejected",
      "cancelled",
    ]) {
      expect(disputeStatusKey(status)).toBeTruthy();
    }
  });

  it("falls back to open rather than rendering no chip at all", () => {
    expect(disputeStatusKey("something_new")).toBe("open");
  });
});

describe("labels", () => {
  it("names each reason in the operator's words", () => {
    expect(reasonLabel("double_billing")).toBe("Double billing");
    expect(statusLabel("resolved_rejected")).toBe("Not upheld");
  });

  it("humanises an unknown value instead of inventing one", () => {
    expect(reasonLabel("brand_new_reason")).toBe("brand new reason");
    expect(statusLabel("brand_new_status")).toBe("brand new status");
  });
});

describe("allowedTransitions", () => {
  it("offers nothing on a closed claim", () => {
    // The backend refuses it too; not offering the action stops the UI producing a certain 400.
    expect(allowedTransitions(dispute({ is_open: false, status: "resolved_accepted" }))).toEqual(
      [],
    );
  });

  it("never offers the state the claim is already in", () => {
    expect(allowedTransitions(dispute({ status: "under_review" }))).not.toContain("under_review");
  });

  it("offers both decisions from an open claim", () => {
    const options = allowedTransitions(dispute({ status: "open" }));
    expect(options).toContain("resolved_accepted");
    expect(options).toContain("resolved_rejected");
  });
});

describe("requiresNote", () => {
  it("requires a note for every terminal decision", () => {
    expect(requiresNote("resolved_accepted")).toBe(true);
    expect(requiresNote("resolved_rejected")).toBe(true);
    expect(requiresNote("cancelled")).toBe(true);
  });

  it("does not require one to advance the workflow", () => {
    expect(requiresNote("under_review")).toBe(false);
    expect(requiresNote("awaiting_customer")).toBe(false);
  });
});

describe("slaRemaining", () => {
  const now = new Date("2026-08-24T12:00:00Z");

  it("counts down in hours inside two days", () => {
    expect(slaRemaining(dispute(), now)).toBe("24h left");
  });

  it("counts down in days beyond two", () => {
    expect(slaRemaining(dispute({ sla_due_at: "2026-08-29T12:00:00Z" }), now)).toBe("5d left");
  });

  it("reports overdue rather than a negative countdown", () => {
    expect(slaRemaining(dispute({ sla_due_at: "2026-08-23T12:00:00Z" }), now)).toBe("24h overdue");
  });

  it("says nothing once the claim is answered", () => {
    // A countdown on a decided claim is history dressed as urgency.
    expect(slaRemaining(dispute({ is_open: false }), now)).toBeNull();
  });

  it("says nothing when no deadline was recorded", () => {
    expect(slaRemaining(dispute({ sla_due_at: null }), now)).toBeNull();
  });

  it("says nothing for an unparseable date rather than NaN", () => {
    expect(slaRemaining(dispute({ sla_due_at: "not-a-date" }), now)).toBeNull();
  });
});

describe("disputeMatches", () => {
  it("matches an empty query", () => {
    expect(disputeMatches(dispute(), "  ")).toBe(true);
  });

  it("matches on reference, customer and invoice", () => {
    expect(disputeMatches(dispute(), "REC-2026")).toBe(true);
    expect(disputeMatches(dispute(), "karim")).toBe(true);
    expect(disputeMatches(dispute(), "100079")).toBe(true);
  });

  it("matches on the humanised reason, not only the raw code", () => {
    expect(disputeMatches(dispute(), "Double billing")).toBe(true);
  });

  it("does not match unrelated text", () => {
    expect(disputeMatches(dispute(), "roaming")).toBe(false);
  });

  it("survives null fields", () => {
    const bare = dispute({ customer_name: null, invoice_number: null, description: null });
    expect(disputeMatches(bare, "karim")).toBe(false);
    expect(disputeMatches(bare, "REC-2026")).toBe(true);
  });
});

describe("isClosed", () => {
  it("reads the backend's own is_open flag rather than re-deriving it", () => {
    expect(isClosed(dispute({ is_open: true }))).toBe(false);
    expect(isClosed(dispute({ is_open: false }))).toBe(true);
  });
});
