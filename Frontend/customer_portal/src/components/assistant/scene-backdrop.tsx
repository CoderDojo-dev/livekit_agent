import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { AnimatePresence, motion } from "motion/react";
import {
  CalendarClock,
  Inbox,
  Layers2,
  MessageCircleQuestion,
  ReceiptText,
  TriangleAlert,
  UserRound,
  Wallet,
  type LucideIcon,
} from "lucide-react";
import { useCopy } from "@/lib/copy";
import { usePortalReducedMotion } from "@/hooks/use-portal-motion";
import { useSceneRoot } from "@/components/shell/scene-root";
import { EASE_OUT, T_PANEL } from "@/components/portal/data";

/**
 * components/assistant/scene-backdrop.tsx — chapitre 40, le fond de la scene.
 *
 * The assistant screen is the only room in the portal with nothing in the
 * middle of it: one orb, one sentence, one button, and a great deal of empty
 * page around them. This component fills that page without putting anything
 * IN it.
 *
 * Five layers, in paint order, every one of them decorative and inert
 * (`pointer-events-none`, `aria-hidden`), sitting at z-0 under a stage that is
 * lifted to z-10 by the route:
 *
 *   1. BRACKETS — four corner rules. They frame the field, so the grid inside
 *      reads as a drawing with edges rather than a texture that ran out.
 *   2. GRID — 64px hairlines drifting exactly one cell per 24s. Radially
 *      masked, because an unmasked grid runs into the topbar and the rail and
 *      immediately reads as a rendering bug rather than as depth.
 *   3. AURORA — one achromatic light, breathing on a 20s cycle behind where
 *      the orb sits. It is the only thing here with any weight to it, and it
 *      is what keeps the near-black canvas from looking switched off.
 *   4. SCAN — a single hairline crossing the field every 11s. One pass, not a
 *      loop of many: it should be noticed about once per visit.
 *   5. PROMPTS — the only layer that means anything. Four slots, each holding
 *      one thing the assistant can actually do, rotating round-robin so the
 *      screen answers "what am I allowed to say?" before the customer has to
 *      ask. Never all at once: one slot changes at a time, which is a rhythm
 *      rather than a slideshow.
 *
 * THE CALL IS THE SUBJECT. Once a conversation starts the whole backdrop drops
 * to a quarter and the prompts leave entirely — during a call the transcript is
 * what the customer is reading, and wallpaper that keeps performing behind it
 * is wallpaper competing with the product.
 *
 * REDUCED MOTION: the CSS layers are already neutralised by the two blocks in
 * styles.css, which match on `*`. The prompt rotation is a JS timer that no
 * media query can reach, so it is never started at all — the four slots render
 * their opening prompt and hold. Nothing here is required to understand or
 * operate the screen.
 */

const PROMPT_ICONS: Record<string, LucideIcon> = {
  ask: MessageCircleQuestion,
  problem: TriangleAlert,
  bill: ReceiptText,
  balance: Wallet,
  request: Inbox,
  callback: CalendarClock,
  person: UserRound,
  plan: Layers2,
};

/* Resolved inside the component, not at module scope: the deck depends on the customer's
   chosen language and module scope runs before any of that is known. */

/**
 * WHERE A PROMPT LANDS.
 *
 * The four chips used to sit at four hard-coded corners, which after the second
 * rotation reads as four little signs bolted to the page rather than as things
 * drifting through it. Every appearance now picks a fresh spot.
 *
 * Random, but never *anywhere*. Three constraints shape the region:
 *
 *  1. THE ORB IS SACRED. The stage owns the middle of the screen — a 320px orb
 *     at rest, its two lines of state copy, and the start control under them.
 *     Chips are therefore confined to the two outer bands, addressed with the
 *     LOGICAL start/end insets so the scene mirrors correctly in Arabic.
 *  2. TWO CHIPS MUST NEVER COLLIDE. Rather than rejection-sampling and hoping,
 *     each of the four slots owns one band-half (start-upper, end-upper,
 *     start-lower, end-lower) and randomises only WITHIN it. Overlap is then
 *     impossible by construction rather than by luck, and the placement still
 *     lands somewhere new every single time.
 *  3. THE TWO SIDES MUST NOT LINE UP. The end-side bands are pushed a few
 *     percent down from the start-side ones, so a left and a right chip never
 *     form an accidental horizontal pair.
 *
 * BELOW md NO PROMPT RENDERS AT ALL. The orb is 320px at rest and a phone
 * column is 375px wide: there is no outer band left to place anything in. The
 * grid, the aurora and the scan still run — those cost nothing in width.
 */
type Placement = {
  /** Logical side, so the scene mirrors under dir="rtl". */
  side: "start" | "end";
  /** Distance from that edge, in percent. */
  inset: number;
  /** Distance from the top, in percent. */
  top: number;
  /** Phase offset for the CSS float, so two chips never breathe in unison. */
  floatDelay: number;
};

/** The four bands. Each is one slot's private region; they do not intersect. */
const BANDS = [
  { side: "start", insetFrom: 3, insetTo: 13, topFrom: 8, topTo: 30 },
  { side: "end", insetFrom: 3, insetTo: 12, topFrom: 15, topTo: 37 },
  { side: "start", insetFrom: 4, insetTo: 14, topFrom: 58, topTo: 80 },
  { side: "end", insetFrom: 3, insetTo: 13, topFrom: 64, topTo: 86 },
] as const;

function between(from: number, to: number): number {
  return from + Math.random() * (to - from);
}

function place(slot: number): Placement {
  const band = BANDS[slot % BANDS.length]!;
  return {
    side: band.side,
    inset: Number(between(band.insetFrom, band.insetTo).toFixed(2)),
    top: Number(between(band.topFrom, band.topTo).toFixed(2)),
    // A whole float cycle is 7s; spreading the offset across it means two chips
    // that happen to appear together still rise and fall out of step.
    floatDelay: Math.round(between(0, 7000)),
  };
}

/** Render order. Indices rather than the band objects: a band only decides
 *  where a chip MAY go, and the slot state decides where it currently is. */
const SLOT_INDICES = BANDS.map((_, index) => index);

/*
 * HOW OFTEN A SLOT CHANGES, AND WHY IT IS A RANGE.
 *
 * The first version ran ONE interval that advanced one slot at a time, strictly
 * round-robin. Two things were wrong with that. It was too fast — a chip that
 * has only just faded in is already being read while its neighbour swaps — and
 * it was too REGULAR: exactly one transition, every 2.6 seconds, forever, in
 * the same order. Metronomic motion in the corner of the eye is the kind a
 * reader starts predicting, and predictable ambient motion is just a tic.
 *
 * Each slot now runs its OWN timer and re-rolls its dwell every cycle inside
 * this range. The four fall out of phase within seconds and stay there, so
 * sometimes nothing is moving, sometimes one chip is, and sometimes three are
 * at once — which is what "drifting" looks like and what a rota never does.
 */
const DWELL_MIN_MS = 7000;
const DWELL_MAX_MS = 15000;

/**
 * The fade, in seconds, applied in BOTH directions.
 *
 * 0.42s -> 0.9s -> 1.5s, over two passes, and the second pass was the one that
 * mattered. These chips are wallpaper: any transition fast enough to register
 * as an EVENT is taking attention a backdrop must never take during a live
 * call. At a second and a half the eye reads it as something drifting at the
 * edge of the room, which is the whole intent.
 *
 * `mode="wait"` on each slot means the outgoing chip completes its fade OUT
 * before the incoming one begins its fade IN, so both halves are always
 * animated and a chip never simply disappears — but it also means a full swap
 * costs 2 x FADE_SECONDS, which is why the dwell range above had to grow with
 * it. Three seconds of transition inside a five-second dwell would leave the
 * slot animating more often than it is still.
 */
const FADE_SECONDS = 1.5;

/** What one slot is showing: which prompt, and where. The two travel together
 *  in ONE state object on purpose — the position has to change on exactly the
 *  frame the prompt does, or the outgoing chip slides to the incoming chip's
 *  spot while it is still fading out. */
type Slot = { prompt: number; at: Placement };

export function SceneBackdrop({ inCall }: { inCall: boolean }) {
  const copy = useCopy();
  const PROMPTS = copy.assistant.prompts;
  const reduce = usePortalReducedMotion();
  const sceneRoot = useSceneRoot();

  /*
   * Opens with the first four prompts — the four most-asked things, in the
   * order copy.ts lists them — each already placed at random inside its band.
   *
   * Randomising in the initialiser is safe HERE and nowhere else in the portal:
   * this route is `ssr: false`, so there is no server render for the client to
   * disagree with. On any SSR route this would be a hydration mismatch.
   */
  const [slots, setSlots] = useState<Slot[]>(() =>
    BANDS.map((_, index) => ({ prompt: index, at: place(index) })),
  );

  useEffect(() => {
    // A rotation nobody asked to see is exactly the animation reduced motion
    // exists to switch off. The opening four stay where they are.
    if (reduce) return;

    const timers: number[] = [];
    // Shared across the four slots so the deck advances rather than each slot
    // cycling its own short loop and two chips ending up on the same prompt.
    let cursor = BANDS.length;

    // setTimeout re-armed on each fire, not setInterval: the whole point is
    // that the next delay is a NEW random draw, which an interval cannot do.
    const schedule = (slot: number) => {
      const dwell = DWELL_MIN_MS + Math.random() * (DWELL_MAX_MS - DWELL_MIN_MS);
      timers[slot] = window.setTimeout(() => {
        const next = cursor % PROMPTS.length;
        cursor += 1;
        // New prompt AND new position in one update: they are one visual event.
        setSlots((previous) => {
          const draft = [...previous];
          draft[slot] = { prompt: next, at: place(slot) };
          return draft;
        });
        schedule(slot);
      }, dwell);
    };

    BANDS.forEach((_, index) => schedule(index));
    return () => {
      for (const timer of timers) window.clearTimeout(timer);
    };
  }, [reduce]);

  /*
   * MOUNTED INTO <main>, WHICH IS THE CONTENT AREA.
   *
   * Portalled, so it escapes the page padding the route root sits inside — but
   * portalled into <main> rather than into <body>. Into the body it spanned the
   * raw VIEWPORT, which is 256px wider than the content area whenever the rail
   * is open: the aurora and the scan centred on the wrong box, so the whole
   * field read as shifted toward the rail, and every prompt chip on the leading
   * side landed underneath it. <main> is the content area by definition, so
   * `absolute inset-0` against it is correct by construction, re-centres itself
   * when the rail collapses, and is clipped by <main>'s own overflow.
   *
   * IT PAINTS AT z-index -1, and that number is load-bearing.
   *
   * At z-0 it would lose. A portal appends LAST in document order, and the
   * route sits in the same z-0 painting group — <TabPanel> animates `y`, and a
   * transformed element forms a stacking context painted in exactly that group
   * — so a tie on z-index is broken by document order and the backdrop would
   * cover the orb, the copy and the controls. The stage's own `z-10` cannot
   * help: that z-index is scoped INSIDE the route's stacking context and cannot
   * lift anything out of one. Verified in the browser, not inferred:
   *
   *     z-index  0  ->  [backdrop, stage, shell]   assistant screen blank
   *     z-index -1  ->  [stage, shell, backdrop]   correct
   *
   * A negative z-index paints after the stacking context's background and
   * before every in-flow box, which is exactly where wallpaper belongs. <main>
   * carries `isolate` so that context is <main> itself and the layer cannot
   * escape underneath the page.
   */
  const scene = (
    <motion.div
      aria-hidden="true"
      className="pointer-events-none absolute inset-0 overflow-hidden"
      style={{ zIndex: "var(--z-backdrop)" }}
      initial={false}
      // Not zero during a call: the field should still be there behind the
      // transcript, just demoted from scenery to texture.
      animate={{ opacity: inCall ? 0.28 : 1 }}
      transition={reduce ? { duration: 0 } : T_PANEL}
    >
      {/* 1 — the field, now the full viewport. The corner brackets that used to
             frame it are gone: they drew the edges of a box, and there is no box
             any more. Three of the four would have ended up behind the rail and
             the top bar in any case. */}
      <span className="scene-grid absolute inset-0" />

      {/* 2 — the light. Sized in vmin so it stays proportional to the room. */}
      <span className="scene-aurora absolute left-1/2 top-[46%] h-[70vmin] w-[70vmin] -translate-x-1/2 -translate-y-1/2" />

      {/* 3 — the pass. */}
      <span className="scene-scan absolute inset-x-[8%] h-px bg-[var(--grid-line-lit)]" />

      {/* 5 — the prompts.
             The POSITIONED element is the one AnimatePresence keys on, so the
             outgoing chip finishes fading out where it was and the incoming one
             fades in at its new spot. Keying an inner span inside a positioned
             wrapper would instead drag the departing chip across the screen to
             the new coordinates first, which is the one motion this scene must
             never make. `mode="wait"` holds the slot empty in between, so a
             chip is never visible in two places at once. */}
      {SLOT_INDICES.map((index) => {
        const slot = slots[index];
        if (!slot) return null;
        const prompt = PROMPTS[slot.prompt] ?? PROMPTS[0]!;
        const Icon = PROMPT_ICONS[prompt.id] ?? MessageCircleQuestion;
        return (
          <AnimatePresence key={index} mode="wait" initial={false}>
            {!inCall ? (
              <motion.div
                // The placement is part of the key: a rotation that happens to
                // repeat a prompt still counts as a new appearance.
                key={prompt.id + "@" + slot.at.top}
                className="scene-float absolute hidden md:block"
                style={{
                  [slot.at.side === "start" ? "insetInlineStart" : "insetInlineEnd"]:
                    slot.at.inset + "%",
                  top: slot.at.top + "%",
                  ["--float-delay" as string]: slot.at.floatDelay + "ms",
                }}
                // The entrance every chip shares, unchanged from the fixed-slot
                // version: rise six pixels out of a four-pixel blur over 420ms,
                // and leave the same way.
                initial={reduce ? { opacity: 0 } : { opacity: 0, y: 6, filter: "blur(4px)" }}
                animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
                exit={reduce ? { opacity: 0 } : { opacity: 0, y: -6, filter: "blur(4px)" }}
                transition={reduce ? { duration: 0 } : { duration: FADE_SECONDS, ease: EASE_OUT }}
              >
                <span className="t-ui inline-flex items-center gap-sp-4 rounded-r-3 border border-stroke-subtle bg-surface-1/50 px-sp-5 py-sp-3 text-ink-4 backdrop-blur-[2px]">
                  <Icon size={13} strokeWidth={1.5} className="shrink-0 text-ink-5" />
                  {prompt.label}
                </span>
              </motion.div>
            ) : null}
          </AnimatePresence>
        );
      })}
    </motion.div>
  );

  // Null for exactly one render, until <main> has mounted and published itself.
  // Rendering into the body as a fallback would be worse than rendering
  // nothing: it would put one frame of a mis-centred field on screen.
  return sceneRoot ? createPortal(scene, sceneRoot) : null;
}
