import { useEffect, useRef, useState } from "react";
import { createOrbRenderer, type OrbHandle } from "./orb-renderer";
import { ORB_STATES, type OrbState } from "@/lib/orb-config";
import { usePortalReducedMotion } from "@/hooks/use-portal-motion";
import { usePreferences } from "@/lib/preferences";
import { cn } from "@/lib/utils";

type OrbProps = {
  state: OrbState;
  /** niveau audio 0..1, pilote l'amplitude du deplacement */
  level?: number;
  size?: number;
  className?: string;
};

/**
 * components/orb/orb.tsx — l'Orbe. Une des six exceptions au cercle interdit.
 * Repli CSS achromatique si WebGL2 est indisponible.
 */
export function Orb({ state, level = 0, size = 320, className }: OrbProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const handleRef = useRef<OrbHandle | null>(null);
  const [fallback, setFallback] = useState(false);
  // The OS media query alone would leave the portal's own "Reduce motion"
  // switch with no effect on the one thing it names.
  const reduced = usePortalReducedMotion();
  const { theme } = usePreferences();
  const dark = theme !== "light";
  // Read through refs so flipping a preference does not re-create the WebGL
  // context; the running frame loop picks the new value up instead.
  const reducedRef = useRef(reduced);
  reducedRef.current = reduced;
  const darkRef = useRef(dark);
  darkRef.current = dark;

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const handle = createOrbRenderer(canvas, state, reducedRef.current, darkRef.current);
    if (!handle) {
      setFallback(true);
      return;
    }
    handleRef.current = handle;
    const onContextLost = (e: Event) => {
      e.preventDefault();
      handleRef.current?.destroy();
      handleRef.current = null;
      setFallback(true);
    };
    canvas.addEventListener("webglcontextlost", onContextLost);
    return () => {
      canvas.removeEventListener("webglcontextlost", onContextLost);
      handleRef.current?.destroy();
      handleRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    handleRef.current?.setState(state);
  }, [state]);

  useEffect(() => {
    handleRef.current?.setLevel(level);
  }, [level]);

  useEffect(() => {
    handleRef.current?.setReducedMotion(reduced);
  }, [reduced]);

  useEffect(() => {
    handleRef.current?.setDark(dark);
  }, [dark]);

  const target = ORB_STATES[state];

  /*
   * THE ATMOSPHERE.
   *
   * This used to live in the fragment shader as `exp(-(r - radius) * 6.2)`
   * folded into the output alpha. The orb's radius is ~0.92 in a uv space whose
   * shortest half-extent is 1.0, so that exponential still carried real alpha at
   * every edge of a SQUARE canvas — invisible as a glow on the near-black page,
   * and a grey RECTANGLE around the orb on the light one.
   *
   * A radial-gradient cannot have that bug: it is circular by construction, it
   * stops where it is told to stop, and it re-themes with one branch. On dark it
   * is light spilling off the body; on light it is the soft occlusion a dark
   * object casts into the page around it, which is the same fact seen the other
   * way up.
   *
   * Sized past the canvas (`-inset-[18%]`) so the falloff has somewhere to go.
   */
  const atmosphere = dark
    ? `radial-gradient(closest-side, rgba(255,255,255,${(target.luminance * 0.16).toFixed(
        3,
      )}) 0%, rgba(255,255,255,${(target.luminance * 0.05).toFixed(3)}) 46%, transparent 72%)`
    : `radial-gradient(closest-side, rgba(0,0,0,${(target.luminance * 0.07).toFixed(
        3,
      )}) 0%, rgba(0,0,0,${(target.luminance * 0.025).toFixed(3)}) 46%, transparent 72%)`;

  return (
    <div
      className={cn("relative select-none", className)}
      style={{ width: size, height: size }}
      aria-hidden="true"
    >
      <div
        className="pointer-events-none absolute -inset-[18%] transition-[background] duration-700"
        style={{ background: atmosphere }}
      />

      {fallback ? (
        <div
          className="relative h-full w-full rounded-[50%] transition-all duration-500"
          style={{
            // The fallback follows the same two-theme rule as the shader: a
            // light body on the dark page, a dark one on the light page.
            background: dark
              ? `radial-gradient(circle at 38% 32%, rgba(255,255,255,${
                  target.luminance * 0.9
                }) 0%, rgba(255,255,255,${target.luminance * 0.22}) 42%, rgba(255,255,255,0.02) 72%, transparent 100%)`
              : `radial-gradient(circle at 38% 32%, rgba(0,0,0,${
                  0.34 + target.luminance * 0.12
                }) 0%, rgba(0,0,0,${0.62 - target.luminance * 0.1}) 52%, rgba(0,0,0,0.72) 100%)`,
            boxShadow: dark
              ? `0 0 ${Math.round(target.rim * 60)}px rgba(255,255,255,${target.luminance * 0.14})`
              : `0 ${Math.round(target.rim * 14)}px ${Math.round(
                  target.rim * 40,
                )}px rgba(0,0,0,${target.luminance * 0.16})`,
          }}
        />
      ) : (
        <canvas ref={canvasRef} className="relative h-full w-full" />
      )}
    </div>
  );
}
