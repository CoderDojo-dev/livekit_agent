import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { useSceneRoot } from "@/components/shell/scene-root";
import { ConstellationLayer } from "@/components/portal/constellation-layer";

/**
 * components/assistant/scene-backdrop.tsx — the field behind the orb.
 *
 * WHAT THIS REPLACED, AND WHY
 * ---------------------------
 * Five hand-built layers used to live here: corner brackets, a drifting 64px
 * grid, a breathing aurora, a periodic scan line, and four rotating PROMPT chips
 * that floated around the orb suggesting things to say. All five are gone.
 *
 * The prompts were the substantive removal. They were the only layer that meant
 * anything, and that was the problem: text that moves, on its own schedule,
 * around the one object the customer is looking at. Nothing else on the screen
 * behaves that way, and a suggestion that relocates while being read is worse
 * than no suggestion. The other four were texture, and texture plus a live orb
 * plus a transcript is three things competing for one person's attention.
 *
 * What is here instead is the SAME field the sign-in screens use. That is the
 * point of it: arriving at the assistant should feel like staying in the same
 * product rather than entering a differently-decorated room.
 *
 * NOT TOUCHING THE ORB
 * --------------------
 * The field is full-bleed but MASKED — erased in an ellipse around the orb,
 * fading to fully drawn further out. Line-work never crosses the orb or crowds
 * its rim, and the separation costs nothing visually: it is an alpha mask on the
 * FIELD, not a glow, a vignette or a drop shadow painted around the orb.
 * Nothing is added on top of anything; the field simply is not there in the
 * middle.
 *
 * THE HOLE IS MEASURED, NOT GUESSED. A hardcoded ellipse was tried first and was
 * wrong immediately: the orb sits about 28% down the content area at rest, not
 * the 46% that looked right, and it moves again when a call starts (the orb
 * grows and the layout switches from a stacked column to a two-column grid) and
 * again on a narrow viewport. So the backdrop measures `[data-orb-anchor]` — an
 * explicit attribute on the orb's wrapper, not a guessed selector — and follows
 * it. A ResizeObserver on both the orb and the scene catches the layout change
 * and the window resize; there is no polling.
 *
 * If the anchor is ever missing the mask is simply not applied, and the field
 * draws edge to edge. That is a slightly busier background, not a broken screen.
 *
 * THE CALL IS THE SUBJECT
 * -----------------------
 * Once a conversation starts the field drops to a quarter. During a call the
 * transcript is what the customer is reading, and a background that keeps
 * performing behind it is a background competing with the product. This is the
 * one behaviour worth keeping from the version before it.
 *
 * PORTALLED INTO <main>, not the route root and not <body> — see scene-root.ts
 * for the two placements that were tried first and what was wrong with each.
 */

/** How much wider than the orb the clear space runs. 1 would trace the orb
 *  exactly and read as a cut-out; this leaves the gap looking deliberate. */
const CLEARANCE = 1.45;

type Hole = { x: number; y: number; rx: number; ry: number };

/** Tracks the orb's centre and radius as a fraction of the scene box.
 *
 * `inCall` is a dependency rather than an observed side effect on purpose. It is
 * the largest layout change on this screen -- the orb grows from its rest size
 * to its call size and the page switches from a stacked column to a two-column
 * grid -- and it is the one moment a stale mask would be most visible. Keying
 * the effect on it means React re-measures and re-observes at that transition
 * without waiting on the ResizeObserver to notice, so the correct geometry does
 * not depend on a callback that only arrives during a rendering step.
 */
function useOrbHole(scene: HTMLElement | null, inCall: boolean): Hole | null {
  const [hole, setHole] = useState<Hole | null>(null);

  useEffect(() => {
    if (!scene) return;

    const measure = () => {
      const anchor = scene.querySelector<HTMLElement>("[data-orb-anchor]");
      if (!anchor) {
        setHole(null);
        return;
      }
      const sceneBox = scene.getBoundingClientRect();
      const orbBox = anchor.getBoundingClientRect();
      if (!sceneBox.width || !sceneBox.height || !orbBox.width) {
        setHole(null);
        return;
      }
      setHole({
        x: ((orbBox.x + orbBox.width / 2 - sceneBox.x) / sceneBox.width) * 100,
        y: ((orbBox.y + orbBox.height / 2 - sceneBox.y) / sceneBox.height) * 100,
        rx: ((orbBox.width * CLEARANCE) / 2 / sceneBox.width) * 100,
        ry: ((orbBox.height * CLEARANCE) / 2 / sceneBox.height) * 100,
      });
    };

    measure();

    // The orb's own box changes when a call starts (ORB_SIZE.rest -> .call) and
    // the scene's changes when the rail collapses or the window resizes. Both
    // are observed, so nothing polls.
    const observer = new ResizeObserver(measure);
    observer.observe(scene);
    const anchor = scene.querySelector<HTMLElement>("[data-orb-anchor]");
    if (anchor) observer.observe(anchor);

    window.addEventListener("resize", measure);

    // The orb animates to its new size over 500ms; the observer follows it the
    // whole way, and this catches the settled value even if it never fires.
    const settled = window.setTimeout(measure, 600);

    return () => {
      observer.disconnect();
      window.clearTimeout(settled);
      window.removeEventListener("resize", measure);
    };
  }, [scene, inCall]);

  return hole;
}

export function SceneBackdrop({ inCall }: { inCall: boolean }) {
  const sceneRoot = useSceneRoot();
  const hole = useOrbHole(sceneRoot, inCall);

  // The inner stop is derived from CLEARANCE, not chosen by eye. The gradient's
  // 100% is the CLEARANCE-scaled radius, so the orb's own edge falls at
  // 1/CLEARANCE of it — 69% at 1.45. Fully clear out to exactly the orb, then
  // fading back to fully drawn across the clearance band, which is the whole
  // reason the band exists. A stop chosen by eye (55% was the first attempt)
  // starts the fade INSIDE the orb, and line-work reappears over its outer ring
  // — the one thing this mask is here to prevent.
  const edge = (100 / CLEARANCE).toFixed(1);
  const mask = hole
    ? `radial-gradient(ellipse ${hole.rx}% ${hole.ry}% at ${hole.x}% ${hole.y}%,` +
      ` transparent 0%, transparent ${edge}%, #000 100%)`
    : undefined;

  const scene = (
    <div
      aria-hidden="true"
      className="pointer-events-none absolute inset-0 z-0 overflow-hidden transition-opacity duration-700"
      style={{ opacity: inCall ? 0.25 : 1 }}
    >
      {/* The surface under the field: painted immediately, kept when the field
       * is skipped for reduced motion, so the screen is never bare. */}
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_center,var(--surface-1)_0%,var(--surface-0)_100%)]" />

      <div
        className="absolute inset-0 transition-[mask-image] duration-500"
        style={mask ? { maskImage: mask, WebkitMaskImage: mask } : undefined}
      >
        {/* Slower and sparser than the auth screens: this sits behind an object
         * that is itself moving and reacting to a voice, and matching the login
         * screen's drift here would read as two animations arguing. */}
        <ConstellationLayer density={1.05} speed={0.75} />
      </div>
    </div>
  );

  return sceneRoot ? createPortal(scene, sceneRoot) : null;
}
