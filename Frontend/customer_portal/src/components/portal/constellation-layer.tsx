import { Suspense, lazy, useEffect, useState } from "react";

/**
 * The drifting line-network itself, filling whatever box it is put in.
 *
 * ONE COPY, TWO PLACES. It sits behind the auth screens and behind the
 * assistant's orb. Those two need different POSITIONING — auth is fixed to the
 * viewport, the assistant is absolute inside <main> — but the field, its
 * lifecycle and its knobs are the same thing, and a third hand-copy is where
 * settings drift apart and the screens stop looking like one product. Callers
 * own the wrapper; this owns the effect.
 *
 * WHY THE PACKAGE IS LOADED LAZILY, AND NOT JUST GATED
 * ----------------------------------------------------
 * `@designcodeio/threeui` touches the DOM when the module is EVALUATED, not when
 * the component renders. A static import therefore puts that side effect in the
 * route's initial graph, and on /assistant — which is `ssr: false` — the server
 * never evaluates the module while the client does. The result was a hydration
 * failure on every load of the assistant screen.
 *
 * Gating the RENDER does not fix it: measured, the error persisted with this
 * component returning null unconditionally, which is what proved the import
 * rather than the markup was at fault. Two other explanations were tried and
 * disproved first — moving this file's own CSS import out, then linking the
 * package's stylesheet from the root — and neither changed anything, because
 * neither of them stopped the module being evaluated during hydration.
 *
 * Deferring the IMPORT does fix it: the module is fetched after mount, so its
 * side effect cannot land inside the hydration pass. It also keeps a 69 kB
 * gzipped dependency out of the initial payload of both screens, which it never
 * needed to be in.
 *
 * WHY IT IS STILL CLIENT-ONLY
 * ---------------------------
 * `enabled` flips in an effect, so nothing renders on the server or during the
 * first client pass. That is both a hydration guarantee and the honest
 * behaviour: this is decoration for a browser and has no business running on a
 * server.
 *
 * REDUCED MOTION
 * --------------
 * Honoured by never enabling it, which also means the package is never fetched.
 * It is a continuously animating field with no still frame worth showing, so
 * pausing it would freeze an arbitrary instant; whatever the caller paints
 * underneath is the honest reduced-motion state.
 *
 * DENSITY
 * -------
 * The variant turns this knob into a node count:
 *   numParticles = max(floor, round(base * density))   // base 70 desktop, 30 mobile
 * and lines are drawn between nodes inside the link radius, so the LINE count
 * grows faster than the node count.
 *
 * The package sets `pointer-events: none` on its own frame, so whatever sits
 * above keeps every click.
 */
const ConstellationField = lazy(async () => {
  const [module] = await Promise.all([
    // The COMPONENT SUBPATH, never the package barrel. A static import from the
    // barrel tree-shakes down to ~344 kB, but a DYNAMIC one cannot: Rollup has
    // to keep whatever the barrel might re-export, and the async chunk came out
    // at 6.4 MB raw / 3 MB gzipped — measured, not guessed. Importing the one
    // component directly gives the bundler a single entry to follow.
    import("@designcodeio/threeui/components/ConstellationField"),
    // Deferred for the same reason, and alongside rather than before: the
    // stylesheet is useless without the component and vice versa.
    import("@designcodeio/threeui/style.css"),
  ]);
  return { default: module.ConstellationField };
});

export function ConstellationLayer({
  /** Node density. See the note above for what it multiplies. */
  density = 1.25,
  /** Drift rate. Slower reads as calmer behind something that is itself moving. */
  speed = 1,
  /** Applied to the wrapper, not to the effect: the package's own `opacity`
   *  knob grades the render, whereas this dims the whole layer as one thing —
   *  which is what "step back while a call is running" means. */
  opacity = 1,
  className,
}: {
  density?: number;
  speed?: number;
  opacity?: number;
  className?: string;
}) {
  const [enabled, setEnabled] = useState(false);

  useEffect(() => {
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
    setEnabled(true);
  }, []);

  if (!enabled) return null;

  return (
    <div
      aria-hidden="true"
      // The `[&>*]` rules force the package's own frame to fill this box; it
      // ships sized to its content otherwise.
      className={`pointer-events-none absolute inset-0 [&>*]:!absolute [&>*]:!inset-0 [&>*]:!h-full [&>*]:!w-full ${className ?? ""}`}
      style={{ opacity }}
    >
      {/* No fallback: the caller has already painted a finished background, and
       * a placeholder would be a flash of something else on top of it. */}
      <Suspense fallback={null}>
        <ConstellationField
          variant="interface-lines"
          mode="dark"
          speed={speed}
          size={1.0}
          length={1.0}
          density={density}
          opacity={1.0}
          hue={0}
          saturation={1.0}
          brightness={1.0}
        />
      </Suspense>
    </div>
  );
}
