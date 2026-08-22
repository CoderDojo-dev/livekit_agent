import { cn } from "@/lib/utils";

/**
 * The product mark — a board of panels.
 *
 * Four tiles in a two-by-two grid, the first one filled. That is what this console IS: a set of
 * surfaces an operator moves between, with one of them open. It reads instantly at 16px, which is
 * the only size that actually matters here, and it is the counterpart to the customer portal's
 * mark: the portal is ONE PERSON's account, this is the BOARD that watches all of them.
 *
 * It replaces two earlier attempts, and both failed for the same reason — they were trying to be
 * clever rather than legible. A shield-and-tick said "security", which this console is not. A
 * hub-and-satellites said the right thing but needed five separate shapes and three connecting
 * strokes to say it, and at 14px that collapses into a smudge.
 *
 * THE PLATE MATCHES THE PORTAL'S, exactly.
 *
 * It used to be `bg-n-12 text-n-0` — a WHITE tile with a black glyph — while the portal's is a dark
 * plate with a white glyph. Two products sitting side by side with inverted marks do not read as
 * one platform. The geometry below is copied from the portal's rail header, token for token:
 * 32px, `rounded-r-2`, a strong hairline, `surface-4` under `ink-1`, one step of elevation. Both
 * values are theme tokens, so it inverts correctly in the light theme for free.
 *
 * Geometric by construction, per the design bible (chapter 4.6, "no perfect circles"): four
 * rectangles, no arcs. The 1.2 corner radius is the squircle the rest of the product uses, not a
 * rounding of a circle.
 *
 * Swapping the identity later means editing this one file; the wordmark string lives separately in
 * lib/nexus/brand.ts.
 */
export function BrandMark({ className }: { className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "inline-flex size-8 shrink-0 items-center justify-center rounded-r-2 border border-stroke-strong bg-surface-4 text-ink-1 shadow-elev-1",
        className,
      )}
    >
      <svg viewBox="0 0 24 24" className="size-[18px]" fill="none" aria-hidden="true">
        {/* The open panel: filled, so the mark has one anchor the eye lands on first. */}
        <rect x="3.4" y="3.4" width="7.8" height="7.8" rx="1.2" fill="currentColor" />
        {/* The three it can move to. */}
        <rect
          x="12.8"
          y="3.4"
          width="7.8"
          height="7.8"
          rx="1.2"
          stroke="currentColor"
          strokeWidth="1.7"
        />
        <rect
          x="3.4"
          y="12.8"
          width="7.8"
          height="7.8"
          rx="1.2"
          stroke="currentColor"
          strokeWidth="1.7"
        />
        <rect
          x="12.8"
          y="12.8"
          width="7.8"
          height="7.8"
          rx="1.2"
          stroke="currentColor"
          strokeWidth="1.7"
        />
      </svg>
    </span>
  );
}
