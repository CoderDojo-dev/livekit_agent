import { motion, useReducedMotion } from "motion/react";
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

/**
 * A two-option switch whose selection slides, and a panel that slides with it.
 *
 * The portal's <Segmented> primitive swaps its pressed colours instantly, which
 * is right for a filter above a table but says nothing about direction. Here the
 * two options are two DIFFERENT FORMS, and the movement is the explanation: the
 * indicator travels to the option you picked and the fields arrive from that same
 * side, so the panel reads as having slid into view rather than been replaced.
 *
 * The spring is deliberately under-damped — it settles with a small overshoot
 * rather than easing flat — because a switch that lands with a little weight
 * feels like a physical control. It is not a bounce you could count; it is one
 * overshoot, over in about a fifth of a second.
 *
 * `layoutId` is what makes the indicator a single travelling element rather than
 * one fading out while another fades in.
 *
 * Reduced motion collapses all of it to a cross-fade: the direction cue is a
 * nicety, and a full-width element sliding across the screen is exactly what
 * somebody with that preference set has asked not to see.
 */

export type SlideTab<T extends string> = {
  value: T;
  label: string;
};

export function SlideTabs<T extends string>({
  tabs,
  value,
  onChange,
  label,
  className,
}: {
  tabs: readonly [SlideTab<T>, SlideTab<T>];
  value: T;
  onChange: (next: T) => void;
  label: string;
  className?: string;
}) {
  const reduced = useReducedMotion();

  return (
    <div
      role="tablist"
      aria-label={label}
      className={cn(
        "relative inline-flex w-full rounded-r-3 border border-stroke-default bg-surface-2 p-[3px]",
        className,
      )}
    >
      {tabs.map((tab) => {
        const selected = tab.value === value;
        return (
          <button
            key={tab.value}
            type="button"
            role="tab"
            aria-selected={selected}
            onClick={() => onChange(tab.value)}
            className={cn(
              "focus-ring t-label relative z-10 flex-1 rounded-r-2 px-sp-4 py-sp-3 transition-colors duration-200",
              selected ? "text-ink-inverse" : "text-ink-3 hover:text-ink-1",
            )}
          >
            {selected ? (
              <motion.span
                layoutId={`slide-tabs-${label}`}
                className="absolute inset-0 -z-10 rounded-r-2 bg-n-12"
                transition={
                  reduced
                    ? { duration: 0.12 }
                    : { type: "spring", stiffness: 420, damping: 17, mass: 0.7 }
                }
              />
            ) : null}
            <span className="relative">{tab.label}</span>
          </button>
        );
      })}
    </div>
  );
}

/**
 * The panel below the switch.
 *
 * NO AnimatePresence, AND THAT IS THE POINT
 * -----------------------------------------
 * Two earlier versions were wrong in opposite directions, and both were caused by
 * having an EXIT animation at all:
 *
 *  - `mode="popLayout"` keeps the outgoing panel mounted while it leaves, so for
 *    the length of the transition both forms are in the DOM — measured at 13
 *    inputs and two submit buttons, the outgoing one still first in document
 *    order, which is the one an autofill or a label lookup finds.
 *  - `mode="wait"` fixed that by unmounting the old panel first, but then the new
 *    one cannot mount until the exit has finished. That delay is visible: you
 *    click, and for a moment the card is empty.
 *
 * Dropping presence entirely removes the choice. A keyed element swaps
 * synchronously — React unmounts the old subtree and mounts the new one in the
 * same commit — so the new fields are on screen in the frame after the click, and
 * there is never a moment when both exist. Only the entrance animates, which is
 * also the only half anybody perceives: nobody watches a panel they just
 * dismissed.
 *
 * `direction` is the side the new panel comes FROM: +1 enters from the right and
 * travels leftward, -1 enters from the left and travels rightward.
 */
export function SlidePanel({
  panelKey,
  direction,
  children,
}: {
  panelKey: string;
  direction: number;
  children: ReactNode;
}) {
  const reduced = useReducedMotion();

  return (
    <motion.div
      // Remounts on every change, which is what replays `initial` -> `animate`.
      key={panelKey}
      initial={{ opacity: 0, x: reduced ? 0 : direction * 28 }}
      animate={{ opacity: 1, x: 0 }}
      transition={
        reduced
          ? { duration: 0.12 }
          : {
              // Under-damped so it arrives with a little weight rather than
              // easing flat — one overshoot, settled inside ~250ms.
              x: { type: "spring", stiffness: 420, damping: 22, mass: 0.7 },
              // Opacity on a clock: a spring on opacity is what made the old
              // version look like it was fading in slowly.
              opacity: { duration: 0.14, ease: "easeOut" },
            }
      }
    >
      {children}
    </motion.div>
  );
}
