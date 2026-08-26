import { ConstellationLayer } from "@/components/portal/constellation-layer";

/**
 * The moving constellation behind /login and /signup.
 *
 * The field itself is <ConstellationLayer>, shared with the assistant screen.
 * This wrapper owns only what is specific to auth: viewport positioning, the
 * background that ships when the field is skipped, and the scrim that keeps a
 * form readable over bright line-work.
 *
 * WHY THE GRADIENT IS NOT PART OF THE EFFECT
 * ------------------------------------------
 * The layer under the field is a real background, painted immediately and never
 * removed. If the effect is skipped for reduced motion, fails, or simply has not
 * mounted yet, the auth screens still sit on a finished surface rather than on
 * whatever the browser's default is. The scrim ON TOP is the other half: the
 * field is bright white line-work, and a form has to stay readable over it.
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
 */
export function AuthBackdrop() {
  return (
    <div aria-hidden="true" className="pointer-events-none fixed inset-0 z-0 overflow-hidden">
      {/* Painted first, kept always. */}
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_center,var(--surface-2)_0%,var(--surface-0)_100%)]" />

      <ConstellationLayer />

      {/* Legibility scrim: darkest in the middle, where the card sits. */}
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_center,var(--surface-0)_0%,transparent_70%)] opacity-80" />
      <div className="absolute inset-0 bg-gradient-to-b from-[var(--surface-0)] via-transparent to-[var(--surface-0)] opacity-70" />
    </div>
  );
}
