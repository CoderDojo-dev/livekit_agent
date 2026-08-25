import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * Guards two properties of the account page that were each got wrong once.
 *
 * 1. THERE IS NEVER A SECOND FORM. `AnimatePresence` with an exit animation
 *    keeps the outgoing panel mounted while it leaves — measured at 13 inputs
 *    and two submit buttons mid-swap, the outgoing form first in document order,
 *    which is the one an autofill or a label lookup finds. A user reported "a
 *    duplicate form behind the existing one" on this exact page.
 *
 * 2. THE NEW PANEL IS NOT DELAYED. The fix for (1) was `mode="wait"`, which
 *    holds the entrance until the exit finishes, and that empty gap was visible.
 *
 * Both come from having an exit at all. A keyed element with no presence wrapper
 * swaps synchronously and has neither problem, so what is pinned here is the
 * absence of AnimatePresence — reaching for it again reintroduces one or the
 * other, and which one is only a choice of mode.
 *
 * Asserted against the source because the portal has no DOM test environment and
 * because the thing worth pinning is the decision, not a frame of an animation.
 */

/** Comments out first: this file explains the bug it guards against BY NAME, and
 *  a scanner that reads its own documentation as code fails on the fix. */
function code(path: string): string {
  return readFileSync(join(import.meta.dirname, path), "utf8")
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/(^|[^:])\/\/.*$/gm, "$1");
}

const SOURCE = code("slide-tabs.tsx");
const SIGNUP = code("../../routes/signup.tsx");

describe("the account panel swaps without a gap and without doubling", () => {
  it("uses no presence wrapper, so there is no exit to wait on or overlap with", () => {
    expect(
      SOURCE,
      "AnimatePresence reintroduces an exit animation: popLayout puts two forms " +
        'on the page, "wait" delays the new one. A keyed element needs neither.',
    ).not.toContain("AnimatePresence");
  });

  it("declares no exit animation", () => {
    expect(SOURCE).not.toMatch(/\bexit=\{/);
  });

  it("remounts on a key, which is what replays the entrance", () => {
    expect(SOURCE).toContain("key={panelKey}");
    expect(SOURCE).toMatch(/initial=\{\{[^}]*opacity: 0/);
  });

  it("keeps opacity on a clock rather than a spring", () => {
    // A spring on opacity has no fixed duration and reads as a slow fade.
    expect(SOURCE).toMatch(/opacity:\s*\{\s*duration:/);
  });

  it("honours reduced motion", () => {
    expect(SOURCE).toContain("useReducedMotion");
  });
});

describe("the slide direction matches the two options", () => {
  /**
   * Requested explicitly: choosing "New customer" moves right-to-left, choosing
   * "Already have a line" moves left-to-right. `direction` is the side the panel
   * comes FROM, so new is +1 and existing is -1. This was shipped inverted once.
   */
  it("sends the new-customer panel in from the right", () => {
    expect(SIGNUP).toMatch(/direction\.current\s*=\s*next === "new" \? 1 : -1/);
  });

  it("feeds direction straight into the initial offset without negating it", () => {
    expect(SOURCE).toMatch(/x:\s*reduced \? 0 : direction \* \d+/);
  });
});
