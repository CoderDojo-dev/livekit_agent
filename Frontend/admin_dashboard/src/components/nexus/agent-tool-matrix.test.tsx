import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AgentToolMatrix } from "./agent-tool-matrix";
import type { AgentToolUsage } from "@/lib/api/agents.server";

/**
 * The tool matrix reports numbers an operator may act on — "the ticketing tool
 * is failing", "this agent never touches knowledge_search" — so the failure that
 * matters is a plausible number that is not true.
 *
 * One shipped already: `formatPercent` takes a RATIO and Intl multiplies by 100,
 * so passing a pre-multiplied value rendered a perfect 100% success rate as
 * "10,000%" and a 2.4% failure rate as "243.1%". It was visible on screen and
 * invisible to types. These tests pin the arithmetic that produced it.
 */

const USAGE: AgentToolUsage = {
  window: {
    days: 30,
    timezone: "UTC",
    from: "2026-07-28T00:00:00+00:00",
    to: "2026-08-26T12:00:00+00:00",
  },
  definitions: {
    agent_kind: "persona_class",
    attribution: "exclusive_recorded_at_execution",
    latency_kind: "median_reported_duration",
    history: "forward_only_no_backfill",
  },
  totals: { calls: 200, failed: 5, distinct_tools: 3, distinct_agents: 2 },
  tools: [
    { tool: "check_customer_tickets", calls: 120, failed: 0, median_duration_ms: 1200, agents: 2 },
    { tool: "create_support_ticket", calls: 60, failed: 5, median_duration_ms: 1700, agents: 1 },
    { tool: "route_to_billing", calls: 20, failed: 0, median_duration_ms: null, agents: 1 },
  ],
  personas: [
    {
      persona: "TriageAgent",
      calls: 140,
      failed: 0,
      distinct_tools: 2,
      tools: [
        {
          tool: "check_customer_tickets",
          calls: 120,
          succeeded: 120,
          failed: 0,
          median_duration_ms: 1200,
          last_used_at: "2026-08-25T10:00:00+00:00",
        },
        {
          tool: "route_to_billing",
          calls: 20,
          succeeded: 20,
          failed: 0,
          median_duration_ms: null,
          last_used_at: "2026-08-25T10:00:00+00:00",
        },
      ],
      daily: [],
    },
    {
      persona: "BillingAgent",
      calls: 60,
      failed: 5,
      distinct_tools: 1,
      tools: [
        {
          tool: "create_support_ticket",
          calls: 60,
          succeeded: 55,
          failed: 5,
          median_duration_ms: 1700,
          last_used_at: "2026-08-25T10:00:00+00:00",
        },
      ],
      daily: [],
    },
  ],
};

function renderMatrix(usage: AgentToolUsage = USAGE) {
  return render(<AgentToolMatrix usage={usage} />);
}

function rowFor(tool: string) {
  const table = screen.getByRole("table", { name: /tool calls by agent/i });
  return within(table).getByRole("row", { name: new RegExp(tool) });
}

describe("AgentToolMatrix", () => {
  it("renders a success rate as a percentage of one, not of a hundred", () => {
    renderMatrix();
    // 120/120 succeeded. The bug rendered this as "10,000%".
    expect(within(rowFor("check_customer_tickets")).getByText("100%")).toBeInTheDocument();
  });

  it("renders a partial success rate correctly", () => {
    renderMatrix();
    // 55 of 60 succeeded = 91.7%, not "9,166.7%".
    expect(within(rowFor("create_support_ticket")).getByText("91.7%")).toBeInTheDocument();
  });

  it("renders the headline failure rate as a small percentage", () => {
    renderMatrix();
    // 5 failures in 200 calls.
    expect(screen.getByText("2.5%")).toBeInTheDocument();
  });

  it("never renders a percentage above one hundred", () => {
    const { container } = renderMatrix();
    // Read per ELEMENT, not from concatenated text: the call count and the rate
    // sit in adjacent cells, so scanning container.textContent joins "120" and
    // "100%" into "120100%" and fails on a component that is correct.
    const percentages = [...container.querySelectorAll("*")]
      .map((node) => node.textContent ?? "")
      .filter((text) => /^\s*[\d.,]+\s*%\s*$/.test(text));
    expect(percentages.length).toBeGreaterThan(0);
    for (const text of percentages) {
      expect(Number.parseFloat(text.replace(/[,%\s]/g, ""))).toBeLessThanOrEqual(100);
    }
  });

  it("shows a dash where an agent never called a tool, not a zero", () => {
    renderMatrix();
    // Billing never called route_to_billing; a blank or a "0" would read as
    // missing data rather than as a finding.
    const row = rowFor("route_to_billing");
    expect(within(row).getAllByText("—").length).toBeGreaterThan(0);
  });

  it("reports an absent latency as unavailable rather than as zero", () => {
    renderMatrix();
    const row = rowFor("route_to_billing");
    expect(within(row).queryByText("0 ms")).not.toBeInTheDocument();
  });

  it("renders every persona as a column", () => {
    renderMatrix();
    const table = screen.getByRole("table", { name: /tool calls by agent/i });
    expect(within(table).getByRole("columnheader", { name: "Triage" })).toBeInTheDocument();
    expect(within(table).getByRole("columnheader", { name: "Billing" })).toBeInTheDocument();
  });

  it("explains where the numbers come from", () => {
    renderMatrix();
    expect(screen.getByText(/Recorded by the worker/i)).toBeInTheDocument();
  });

  it("shows an empty state rather than an empty grid when nothing was recorded", () => {
    renderMatrix({
      ...USAGE,
      totals: { calls: 0, failed: 0, distinct_tools: 0, distinct_agents: 0 },
      tools: [],
      personas: [],
    });
    expect(screen.getByText("No tool calls recorded")).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });
});
