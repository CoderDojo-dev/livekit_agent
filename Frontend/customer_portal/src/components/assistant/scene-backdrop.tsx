import { createPortal } from "react-dom";
import { useSceneRoot } from "@/components/shell/scene-root";
import { ConstellationLayer } from "@/components/portal/constellation-layer";
import { usePreferences } from "@/lib/preferences";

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
 * NO CLEARED RING AROUND THE ORB
 * ------------------------------
 * There was one, and it is worth saying why it went. The field used to be masked
 * by an ellipse measured off the orb's own box, so line-work stopped short of it
 * and resumed further out. The intent was to keep the orb uncrowded. What it
 * actually produced was a visible circle of empty page around the orb — a hard
 * negative-space halo that read as another ring drawn around it, which is the
 * one thing the resting orb had just had removed from it.
 *
 * The separation it was protecting is already there without any mask: the field
 * is hairline strokes at low contrast, the orb is a lit solid body with a strong
 * fresnel edge, and during a call the whole field drops to a quarter. Nothing
 * needs to be erased for the orb to sit clearly in front of it.
 *
 * THE LIGHT BEHIND THE ORB IS NOT HERE
 * ------------------------------------
 * It lives in the route, inside the orb's own box — see the ORB block in
 * routes/_portal/assistant.tsx. It was briefly a layer in this backdrop, centred
 * on the panel with `left-1/2 top-1/2`, and that was wrong by 260px
 * horizontally and 133px vertically: on the two-column layout the orb sits in
 * the left column and well above the panel's middle, so the glow sat off it and
 * read as a mistake. Nesting it in the orb's box makes it correct in every
 * layout by construction rather than by measurement.
 *
 * THE CALL IS THE SUBJECT
 * -----------------------
 * Once a conversation starts the field drops to a quarter. During a call the
 * transcript is what the customer is reading, and a background that keeps
 * performing behind it is a background competing with the product.
 *
 * THE CUSTOMER CAN TURN IT OFF
 * ----------------------------
 * `preferences.backgroundAnimation`, under Appearance. Off is not a paused field
 * and not a dimmed one: it is FLAT BLACK, with the radial wash removed as well
 * as the field. That is deliberate — the wash is the softer half of the same
 * decoration, and leaving it behind would answer "turn the background off" with
 * a background that is merely quieter. Nothing else about the screen changes;
 * the orb keeps its own light and keeps reacting to the conversation.
 *
 * Black rather than `--surface-0`, and it re-themes with the rest of the portal:
 * `--n-0` is the extreme of the grey scale, #000 on the dark theme the assistant
 * is designed for and #fff on the light one — so "just black" is what a customer
 * on the dark theme gets, without printing white ink onto a black field for the
 * one on the light theme.
 *
 * PORTALLED INTO <main>, not the route root and not <body> — see scene-root.ts
 * for the two placements that were tried first and what was wrong with each.
 */
export function SceneBackdrop({ inCall }: { inCall: boolean }) {
  const sceneRoot = useSceneRoot();
  const { backgroundAnimation } = usePreferences();

  const scene = (
    <div
      aria-hidden="true"
      className="pointer-events-none absolute inset-0 z-0 overflow-hidden transition-opacity duration-700"
      /* The dimming during a call is the field stepping back behind the
       * transcript. With no field there is nothing to step back, and dimming a
       * flat fill would just show the page through it. */
      style={{ opacity: !backgroundAnimation || !inCall ? 1 : 0.25 }}
    >
      {backgroundAnimation ? (
        <>
          {/* The surface under the field: painted immediately, kept when the
           * field is skipped for reduced motion, so the screen is never bare. */}
          <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_center,var(--surface-1)_0%,var(--surface-0)_100%)]" />

          {/* Slower and sparser than the auth screens: this sits behind an object
           * that is itself moving and reacting to a voice, and matching the login
           * screen's drift here would read as two animations arguing. */}
          <ConstellationLayer density={1.05} speed={0.75} />
        </>
      ) : (
        <div className="absolute inset-0 bg-n-0" />
      )}
    </div>
  );

  return sceneRoot ? createPortal(scene, sceneRoot) : null;
}
