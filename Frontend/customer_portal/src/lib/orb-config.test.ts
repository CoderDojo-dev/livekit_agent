import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { ORB_ACTIVE_STATES, ORB_STATES, type OrbState } from "@/lib/orb-config";

/**
 * The resting treatment must exist at rest and NOWHERE ELSE.
 *
 * `rest` gates two things in the renderer — the specular sheen gliding over the surface
 * and the slow breath in the radius. Both are idle-scene flourishes that would be a
 * distraction during a call.
 *
 * The gate is a number rather than a branch precisely so it interpolates like every
 * other uniform and the form rounds back to a sphere as the call connects; the cost of
 * that choice is that a new state added to the table without `rest: 0` would silently
 * hold the faceted body through a live conversation.
 *
 * That is exactly the kind of mistake nobody makes on the day and everybody makes six
 * months later, which is what this test is for.
 *
 * (It replaces a test of the same shape guarding `halo`, the pair of hairline rings
 * that used to orbit the resting body. Those were removed: an element beside the orb
 * is not the orb, and breaking a sphere's rotational symmetry is better done by
 * changing the body than by putting something in orbit around it.)
 */
describe("orb resting treatment gating", () => {
  it("is on only in the resting state", () => {
    expect(ORB_STATES.disconnected.rest).toBe(1);
  });

  it("is off in every state a call can reach", () => {
    for (const state of ORB_ACTIVE_STATES) {
      expect(ORB_STATES[state].rest, `${state} must not wear the resting form`).toBe(0);
    }
  });

  it("is off in every state that is not the resting one", () => {
    const states = Object.keys(ORB_STATES) as OrbState[];
    for (const state of states) {
      if (state === "disconnected") continue;
      expect(ORB_STATES[state].rest, `${state} must not wear the resting form`).toBe(0);
    }
  });

  it("keeps the resting body inside its frame", () => {
    // World units map to the canvas half-extent at roughly 0.66, and the octahedron
    // blend pushes the silhouette OUT along its vertices relative to a sphere of the
    // same radius. The body has to stay clear of the canvas edge or the corners that
    // make the rotation legible are the first thing to get clipped — which is a
    // failure that only shows at the two angles where it is worst, so it is asserted
    // here rather than left to be noticed.
    expect(ORB_STATES.disconnected.radius).toBeLessThan(0.95);
  });

  it("leaves the surface texture ungated, so the resting body stays granular", () => {
    // THIS GATE HAS BEEN ADDED AND REMOVED TWICE.
    //
    // `surf` and `grain` are the two terms that put texture on the surface. A
    // previous pass scaled both by (1 - u_rest) to sand the resting orb smooth,
    // which is the opposite of what it is meant to look like: the resting body is
    // a dark, densely granulated mass, matching one of the in-call states.
    //
    // Re-introducing that factor would silently smooth it back out — no error, no
    // failing render, just the wrong orb — so the renderer source is asserted
    // directly. Comments are stripped first: this file names the bug it guards
    // against, and a scanner that reads its own documentation as code fails on
    // the fix.
    const shader = readFileSync(
      join(import.meta.dirname, "../components/orb/orb-renderer.ts"),
      "utf8",
    )
      .replace(/\/\*[\s\S]*?\*\//g, "")
      .replace(/(^|[^:])\/\/.*$/gm, "$1");

    expect(shader, "surface texture must not be scaled by the resting gate").not.toMatch(
      /1\.0\s*-\s*u_rest/,
    );
    for (const term of ["float surf =", "float grain ="]) {
      const line = shader.slice(shader.indexOf(term)).split(";")[0];
      expect(line, `${term} must not multiply by a rest-derived factor`).not.toContain("texture");
    }
  });
});
