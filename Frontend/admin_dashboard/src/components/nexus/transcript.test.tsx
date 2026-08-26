import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { SentimentRow, TranscriptTurnRow } from "@/lib/api/sessions.server";
import { Transcript } from "./transcript";

/**
 * The persona badge is an ATTRIBUTION, so it belongs on the agent's lines only.
 *
 * `active_agent` is stamped on every turn the worker stores, caller turns included: it
 * records which persona was holding the call when the caller spoke, not who spoke. The
 * transcript rendered it unconditionally, so a caller's line read
 *
 *     #12  Caller  TechnicalAgent
 *
 * which labels the customer with the name of the machine they were talking to. Both
 * assertions below are needed: dropping the badge from the caller is only correct if it
 * still appears for the agent, and a test that checked only the caller would pass just
 * as happily if the badge were removed from the component altogether.
 */
function turn(overrides: Partial<TranscriptTurnRow> = {}): TranscriptTurnRow {
  return { index: 1, speaker: "agent", agent: "TechnicalAgent", text: "hello", ...overrides };
}

const NO_SENTIMENT: SentimentRow[] = [];

describe("Transcript persona badge", () => {
  it("shows the persona on an agent turn", () => {
    render(<Transcript turns={[turn({ index: 11, speaker: "agent" })]} sentiment={NO_SENTIMENT} />);

    const row = screen.getByText("Agent").closest("li");
    expect(row).not.toBeNull();
    expect(within(row!).getByText("TechnicalAgent")).toBeInTheDocument();
  });

  it("does not show the persona on a caller turn, even when the row carries one", () => {
    render(
      <Transcript
        turns={[turn({ index: 12, speaker: "caller", agent: "TechnicalAgent" })]}
        sentiment={NO_SENTIMENT}
      />,
    );

    expect(screen.getByText("Caller")).toBeInTheDocument();
    expect(screen.queryByText("TechnicalAgent")).not.toBeInTheDocument();
  });

  it("keeps the two sides distinct in one conversation", () => {
    render(
      <Transcript
        turns={[
          turn({ index: 11, speaker: "agent" }),
          turn({ index: 12, speaker: "caller" }),
          turn({ index: 13, speaker: "agent" }),
        ]}
        sentiment={NO_SENTIMENT}
      />,
    );

    // Two agent turns carry the badge; the caller turn between them does not.
    expect(screen.getAllByText("TechnicalAgent")).toHaveLength(2);
  });
});
