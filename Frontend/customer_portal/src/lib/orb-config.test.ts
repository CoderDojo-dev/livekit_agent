import { describe, expect, it } from "vitest";
import { ORB_ACTIVE_STATES, ORB_STATES, type OrbState } from "@/lib/orb-config";

/**
 * The resting crown must exist at rest and NOWHERE ELSE.
 *
 * `halo` gates three things in the renderer at once — the orbital rings, the gliding
 * highlight and the breath in the radius — and every one of them is an idle-scene
 * flourish that would be a distraction during a call. The gate is a number rather than
 * a branch precisely so it interpolates like every other uniform and the crown retracts
 * smoothly as the call connects; the cost of that choice is that a new state added to
 * the table without `halo: 0` would silently wear the crown through a live conversation.
 *
 * That is exactly the kind of mistake nobody makes on the day and everybody makes six
 * months later, which is what this test is for.
 */
describe("orb halo gating", () => {
  it("is on only in the resting state", () => {
    expect(ORB_STATES.disconnected.halo).toBe(1);
  });

  it("is off in every state a call can reach", () => {
    for (const state of ORB_ACTIVE_STATES) {
      expect(ORB_STATES[state].halo, `${state} must not wear the resting crown`).toBe(0);
    }
  });

  it("is off in every state that is not the resting one", () => {
    const states = Object.keys(ORB_STATES) as OrbState[];
    for (const state of states) {
      if (state === "disconnected") continue;
      expect(ORB_STATES[state].halo, `${state} must not wear the resting crown`).toBe(0);
    }
  });

  it("keeps the resting body clear of the rings it is drawn inside", () => {
    // The renderer places the hairlines at world radii 0.95 and 1.10 on a plane through
    // the origin. If the body ever grew past them the crown would be swallowed by the
    // silhouette, which is not a subtle failure but is an easy one to introduce while
    // tuning presence — so the relationship is asserted rather than left in a comment.
    expect(ORB_STATES.disconnected.radius).toBeLessThan(0.95);
  });
});
