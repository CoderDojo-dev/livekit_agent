import { useEffect, useState, type ReactNode } from "react";
import { motion, useReducedMotion } from "motion/react";
import { AuthBackdrop } from "@/components/portal/auth-backdrop";
import { Card } from "@/components/portal/primitives";

/**
 * The frame /login and /signup share: constellation behind, one card in front.
 *
 * WHY BOTH PAGES GO THROUGH ONE COMPONENT
 * ---------------------------------------
 * They are two halves of one moment. Written separately they drifted — different
 * padding, different card widths, and a backdrop that would have had to be wired
 * into each of them by hand. The transition between them also has to be defined
 * once to look like a transition at all rather than two unrelated entrances.
 *
 * THE 80% SCALE
 * -------------
 * The signup card is tall — eight fields, three section headings and a notice —
 * and on a laptop that pushed the submit button below the fold. Scaling the card
 * rather than shrinking the type keeps every proportion the design system chose
 * and simply presents the whole thing smaller, which is what "fit on the screen"
 * actually means. `h-screen` + `overflow-hidden` on the frame guarantees the page
 * itself never scrolls; the card keeps an internal scroll for viewports too short
 * for even the scaled version, so nothing is ever clipped away unreachably.
 *
 * Scaling is skipped when the viewport is tall enough not to need it, because
 * shrinking a card that already fits just makes it harder to read for no gain.
 */

/** Below this, the tall signup card needs scaling to clear the fold. */
const SCALE_BELOW_PX = 900;
const SCALE = 0.8;

export function AuthShell({
  children,
  width = 380,
  /** Tall forms opt in; the short login card is left at full size. */
  scaleToFit = false,
}: {
  children: ReactNode;
  width?: number;
  scaleToFit?: boolean;
}) {
  const reduced = useReducedMotion();
  const [scaled, setScaled] = useState(false);

  useEffect(() => {
    if (!scaleToFit) return;
    const measure = () => setScaled(window.innerHeight < SCALE_BELOW_PX);
    measure();
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, [scaleToFit]);

  return (
    <div className="relative flex h-screen items-center justify-center overflow-hidden px-sp-5 sm:px-sp-8">
      <AuthBackdrop />

      <motion.div
        // The shared entrance. Both routes run it, so moving between them reads
        // as one surface being replaced rather than two pages loading.
        initial={reduced ? { opacity: 0 } : { opacity: 0, y: 16, scale: 0.97 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        transition={
          reduced ? { duration: 0.15 } : { type: "spring", stiffness: 260, damping: 24, mass: 0.9 }
        }
        className="relative z-10"
        style={{ width: "100%", maxWidth: `${width}px` }}
      >
        <div
          style={
            scaled ? { transform: `scale(${SCALE})`, transformOrigin: "center center" } : undefined
          }
        >
          <Card
            inset={false}
            className="overflow-y-auto p-sp-6 sm:p-sp-8"
            // The card lives INSIDE the scaled wrapper, so its own height is in
            // unscaled layout pixels while the space it has to fit into is
            // measured on screen. A flat `max-h-[92vh]` therefore clipped at 92%
            // of the viewport in LAYOUT px, which after a 0.8 transform is only
            // 74% of the screen — the submit button ended up below the card's own
            // scroll on a laptop, which is exactly what the scaling was meant to
            // prevent. Dividing by the scale converts the budget into the space
            // the card is actually measured in.
            style={{ maxHeight: `calc(92vh / ${scaled ? SCALE : 1})` }}
          >
            {children}
          </Card>
        </div>
      </motion.div>
    </div>
  );
}
