import { useEffect, useState } from "react";
import { ConstellationField } from "@designcodeio/threeui";
import "@designcodeio/threeui/style.css";

/**
 * The moving constellation behind the sign-in screen.
 *
 * The same component the customer portal puts behind its auth screens, on
 * purpose: these are two halves of one platform, and the sign-in screen is
 * where that is either established or lost.
 *
 * WHY IT IS CLIENT-ONLY
 * ---------------------
 * The effect mounts an isolated sandbox that runs its own canvas loop. Rendering
 * that during SSR would put markup in the server response that the browser's
 * first render does not produce, which is a hydration failure — the same class of
 * bug that the dashboard's loading bar had. It also has no business running on a
 * server: it is decoration for a browser. So it renders nothing until mounted,
 * and the gradient underneath is what the server sends.
 *
 * WHY THE GRADIENT IS NOT PART OF THE EFFECT
 * ------------------------------------------
 * The layer under the field is a real background, painted immediately and never
 * removed. If the effect is skipped for reduced motion, fails, or simply has not
 * mounted yet, the auth screens still sit on a finished surface rather than on
 * whatever the browser's default is. The scrim ON TOP is the other half: the
 * field is bright white line-work, and a form has to stay readable over it.
 *
 * REDUCED MOTION
 * --------------
 * Honoured by not mounting the field at all. It is a continuously animating
 * full-screen field with no still frame worth showing, so pausing it would leave
 * an arbitrary freeze; the gradient is the honest reduced-motion state.
 *
 * WHY z-0 AND NOT -z-10
 * ---------------------
 * A negative z-index paints behind the nearest ancestor that establishes a
 * stacking context, and when none does, behind the page background itself. The
 * customer portal happened to survive that because it carries its colour on
 * <html>; the admin dashboard puts an opaque colour on <body>, so the field was
 * mounted, sized, animating — and completely invisible. Sitting at z-0 with the
 * card lifted above it does not care which element holds the background.
 *
 * DENSITY
 * -------
 * The variant turns this knob into a node count:
 *   numParticles = max(floor, round(base * density))   // base 70 desktop, 30 mobile
 * and the lines are drawn between nodes that fall within the link radius, so the
 * LINE count grows faster than the node count does. 1.25 is therefore a small
 * step in the number here (70 -> 88 desktop, 30 -> 38 mobile) and a larger one in
 * the amount of line-work actually on screen, which is what is being asked for.
 * Well short of the point where a login form stops being the thing you look at.
 *
 * The field is inert to the pointer — the package sets `pointer-events: none` on
 * its own frame — so the form above it keeps every click.
 */
export function AuthBackdrop() {
  const [enabled, setEnabled] = useState(false);

  useEffect(() => {
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
    setEnabled(true);
  }, []);

  return (
    <div aria-hidden="true" className="pointer-events-none fixed inset-0 z-0 overflow-hidden">
      {/* Painted first, kept always. */}
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_center,var(--surface-2)_0%,var(--surface-0)_100%)]" />

      {enabled ? (
        <div className="absolute inset-0 [&>*]:!absolute [&>*]:!inset-0 [&>*]:!h-full [&>*]:!w-full">
          <ConstellationField
            variant="interface-lines"
            mode="dark"
            speed={1.0}
            size={1.0}
            length={1.0}
            density={1.25}
            opacity={1.0}
            hue={0}
            saturation={1.0}
            brightness={1.0}
          />
        </div>
      ) : null}

      {/* Legibility scrim: darkest in the middle, where the card sits. */}
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_center,var(--surface-0)_0%,transparent_70%)] opacity-80" />
      <div className="absolute inset-0 bg-gradient-to-b from-[var(--surface-0)] via-transparent to-[var(--surface-0)] opacity-70" />
    </div>
  );
}
