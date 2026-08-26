import { useEffect, useMemo, useRef } from "react";
import {
  useAgent,
  useSessionContext,
  useTextStream,
  useTranscriptions,
} from "@livekit/components-react";
import { AnimatePresence, motion } from "motion/react";
import { LoaderCircle } from "lucide-react";

import { toOrbState } from "@/lib/orb-state";
import {
  parseToolEvent,
  timestampMs,
  toolEventText,
  isWriteTool,
  type ToolEvent,
} from "@/lib/tool-events";
import { T_BASE, T_MICRO } from "@/components/portal/data";
import { ToolEventRow } from "@/components/assistant/tool-event-row";
import { WorkingIndicator } from "@/components/assistant/working-indicator";
import { useCopy } from "@/lib/copy";
import { usePreferences } from "@/lib/preferences";

/*
 * Port of apps/client-widget/src/components/app/live-conversation.tsx.
 * The behaviour (new messages fade in, older ones fade out, tool calls in
 * real time, customer and agent names visible) is already solved there; this
 * file keeps the logic and swaps the external stylesheet for portal tokens.
 *
 * Tool events are intentionally separate from transcripts. The topic carries
 * only safe display metadata; the full durable transcript lives in PostgreSQL
 * via ConversationWriter. This UI is a window, not a store — deliberately
 * ephemeral.
 */
const TOOL_EVENT_TOPIC = "telecom.tool-events";

/**
 * How much of the conversation stays on screen.
 *
 * Three was too few to read along with. A caller who looked away for one
 * exchange came back to a panel where everything they had missed was already
 * gone: the assistant answers, calls a tool and asks the next question in the
 * space of a few seconds, which is three items on its own, so the caller's own
 * last sentence was evicted before they had finished hearing the reply to it.
 *
 * Five keeps the whole of the current exchange — question, tool, answer, next
 * question — visible at once, which is the unit a caller actually reads.
 */
const MAX_VISIBLE_ITEMS = 5;

/**
 * Opacity and scale by age, newest first.
 *
 * The old ramp was 1 / 0.52 / 0.22: the second-oldest turn was already halfway
 * to gone and the third was barely legible, which is the "previous messages
 * disappear so fast" the panel was accused of. It fell off a cliff because it
 * had only three steps to spend. Five steps let it decay gently instead — every
 * line on screen stays readable, and depth is carried by a soft gradient rather
 * than by one item being bright and the rest being ghosts.
 */
const DEPTH_OPACITY = [1, 0.78, 0.58, 0.4, 0.26] as const;
const DEPTH_SCALE = [1, 0.99, 0.982, 0.976, 0.97] as const;

function depthStyle(depth: number): { opacity: number; scale: number } {
  const index = Math.min(Math.max(depth, 0), DEPTH_OPACITY.length - 1);
  // The clamp above already guarantees a hit; the `?? last` keeps the return
  // type a plain number under noUncheckedIndexedAccess without a cast.
  const last = DEPTH_OPACITY.length - 1;
  return {
    opacity: DEPTH_OPACITY[index] ?? DEPTH_OPACITY[last]!,
    scale: DEPTH_SCALE[index] ?? DEPTH_SCALE[last]!,
  };
}

type StreamItem = {
  id: string;
  role: "caller" | "agent" | "tool";
  text: string;
  timestamp: number;
  partial?: boolean;
  status?: "done" | "error";
  persona?: string | null;
  name?: string;
};

export function LiveStream({
  participantName,
  onToolEvent,
}: {
  participantName: string;
  onToolEvent?: (event: ToolEvent) => void;
}) {
  const copy = useCopy();
  const session = useSessionContext();
  const agent = useAgent();
  // "Show captions by default" governs the spoken transcript only. Tool events
  // are actions taken on the account, not captions, and stay visible.
  const { captions } = usePreferences();

  /*
   * useTranscriptions consumes lk.transcription text streams.
   * Interim and final streams share lk.segment_id, allowing cumulative
   * partial text to update the same visual turn instead of creating duplicates.
   */
  const transcriptions = useTranscriptions({ room: session.room });

  const { textStreams: toolStreams } = useTextStream(TOOL_EVENT_TOPIC, {
    room: session.room,
  });

  // Report tool events to the parent (e.g. so it knows a write tool ran and
  // activity should be refetched after the call).
  useEffect(() => {
    if (!onToolEvent) return;
    for (const stream of toolStreams) {
      const event = parseToolEvent(stream.text);
      if (event) onToolEvent(event);
    }
  }, [toolStreams, onToolEvent]);

  const items = useMemo(() => {
    const transcriptBySegment = new Map<string, StreamItem>();
    const localIdentity = session.room.localParticipant.identity;

    for (const stream of captions ? transcriptions : []) {
      const attributes = stream.streamInfo.attributes ?? {};
      const segmentId =
        attributes["lk.segment_id"] ||
        attributes["lk.transcribed_track_id"] ||
        stream.streamInfo.id;
      const isFinal = attributes["lk.transcription_final"] === "true";
      const text = stream.text.trim();
      if (!text) continue;

      const item: StreamItem = {
        id: ["transcript", stream.participantInfo.identity, segmentId].join(":"),
        role: stream.participantInfo.identity === localIdentity ? "caller" : "agent",
        text,
        timestamp: timestampMs(stream.streamInfo.timestamp),
        partial: !isFinal,
      };

      const current = transcriptBySegment.get(item.id);
      // Interim streams update continuously; final streams always replace.
      if (!current || isFinal || item.text.length >= current.text.length) {
        transcriptBySegment.set(item.id, item);
      }
    }

    const toolItems: StreamItem[] = toolStreams.flatMap((stream) => {
      const event = parseToolEvent(stream.text);
      if (!event) return [];
      return [
        {
          id: `tool:${event.id}`,
          role: "tool" as const,
          name: event.name,
          text: toolEventText(event),
          status: event.status,
          timestamp: timestampMs(event.created_at || stream.streamInfo.timestamp),
        },
      ];
    });

    /*
     * Keep only the latest MAX_VISIBLE_ITEMS visual events. AnimatePresence
     * fades older events out when new ones arrive.
     */
    return [...transcriptBySegment.values(), ...toolItems]
      .sort((left, right) => left.timestamp - right.timestamp)
      .slice(-MAX_VISIBLE_ITEMS);
  }, [session.room, transcriptions, toolStreams, captions]);

  /*
   * KEEP THE NEWEST TURN IN VIEW.
   *
   * The stack is centred in its panel (see the transcript column in
   * routes/_portal/assistant.tsx), which is right while the conversation is
   * shorter than the panel. Once it is taller — five turns, or two long ones —
   * centring alone would leave the newest line below the fold, and the caller
   * would be reading the middle of the conversation while the assistant spoke
   * the end of it. The sentinel sits after the last item, so scrolling it into
   * view pins the bottom edge without the component having to know which
   * ancestor is the scroller.
   *
   * `block: "nearest"` is deliberate: when nothing overflows this is a no-op,
   * so the centred short-conversation layout is never disturbed.
   *
   * Instant, not smooth. The dependency includes the newest item's TEXT because an
   * interim transcript grows token by token, so this fires many times a second while
   * someone is talking; a smooth scroll would spend that whole time interrupting and
   * restarting its own animation, which reads as stutter rather than as motion. It also
   * makes the reduced-motion preference moot here, which is the right outcome — pinning
   * the bottom edge of a caption pane is not an animation anyone asked for.
   */
  const endRef = useRef<HTMLDivElement | null>(null);
  const newest = items.length ? items[items.length - 1] : undefined;
  const lastId = newest?.id ?? null;
  const lastText = newest?.text ?? "";
  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "nearest", behavior: "auto" });
  }, [lastId, lastText]);

  if (!session.isConnected && items.length === 0) {
    return (
      <p className="t-caption text-ink-5" aria-hidden="true">
        {captions ? copy.assistant.stream.willAppear : copy.assistant.stream.captionsOff}
      </p>
    );
  }

  return (
    <section
      aria-label={copy.assistant.stream.heading}
      aria-live="polite"
      aria-atomic="false"
      className="w-full max-w-2xl"
    >
      <div className="mb-sp-4 flex items-center justify-between">
        <span className="t-micro-2 text-ink-5">{copy.assistant.stream.heading}</span>
        <span className="t-micro-2 text-ink-5">
          {copy.assistant.state[toOrbState(agent.state, session.isConnected)].label}
        </span>
      </div>

      <div className="flex flex-col gap-sp-4">
        <AnimatePresence initial={false} mode="popLayout">
          {items.map((item, index) => {
            const depth = items.length - 1 - index;
            const { opacity, scale } = depthStyle(depth);
            return (
              <motion.article
                key={item.id}
                layout="position"
                data-depth={depth}
                initial={{ opacity: 0, y: 10, scale: 0.985 }}
                animate={{ opacity, y: 0, scale }}
                exit={{ opacity: 0, y: -8, scale: 0.96 }}
                transition={T_BASE}
                className="rounded-r-4 border border-stroke-subtle bg-surface-2 px-sp-6 py-sp-5"
              >
                {item.role === "tool" ? (
                  <ToolEventRow
                    name={item.name ?? ""}
                    text={item.text}
                    status={item.status ?? "done"}
                  />
                ) : (
                  <>
                    <div className="t-micro-2 text-ink-5">
                      {item.role === "caller"
                        ? participantName
                        : (item.persona ?? copy.assistant.stream.assistant)}
                    </div>
                    <p dir="auto" className="t-body mt-sp-2 text-ink-1">
                      {item.text}
                      {item.partial && depth === 0 ? (
                        <span className="assistant-caret" aria-hidden="true" />
                      ) : null}
                    </p>
                  </>
                )}
              </motion.article>
            );
          })}
        </AnimatePresence>

        {/*
          "Checking this for you…" belongs at the FOOT of the conversation.
          It was rendered above the list, which put the newest thing happening
          at the top of a stack whose newest message is at the bottom — so the
          eye had to jump back up to find out the assistant was still working,
          and the indicator sat on top of the oldest, most faded turn.

          The list is sorted oldest-first and the depth shading keeps the last
          item at full opacity, so the bottom edge is where "now" lives. This is
          the next thing that will happen, so it goes after the last thing that
          did.
        */}
        <WorkingIndicator active={agent.state === "thinking"} />

        {/* Bottom edge of the conversation — see the scroll effect above. */}
        <div ref={endRef} aria-hidden="true" />

        {items.length === 0 && session.isConnected ? (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={T_MICRO}
            className="flex items-center gap-sp-3 text-ink-5"
          >
            {captions ? (
              <>
                <LoaderCircle size={14} strokeWidth={1.5} aria-hidden="true" />
                <span className="t-caption">{copy.assistant.stream.waiting}</span>
              </>
            ) : (
              <span className="t-caption">{copy.assistant.stream.captionsOff}</span>
            )}
          </motion.div>
        ) : null}
      </div>
    </section>
  );
}
