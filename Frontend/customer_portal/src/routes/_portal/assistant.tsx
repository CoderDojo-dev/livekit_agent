import { useCallback, useEffect, useState } from "react";
import { createFileRoute } from "@tanstack/react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useAgent, useSessionContext } from "@livekit/components-react";
import { AnimatePresence, motion } from "motion/react";
import {
  AudioLines,
  Captions,
  CaptionsOff,
  LockKeyhole,
  Mic,
  MicOff,
  PhoneCall,
  PhoneOff,
  Volume2,
  VolumeX,
} from "lucide-react";
import { Orb } from "@/components/orb/orb";
import { OrbPlinth } from "@/components/orb/orb-plinth";
import { ORB_SIZE, type OrbState } from "@/lib/orb-config";
import { toOrbState } from "@/lib/orb-state";
import { useOrbLevel } from "@/hooks/use-orb-level";
import { useInputControls } from "@/hooks/use-input-controls";
import { useCustomerName } from "@/hooks/use-customer-name";
import { usePortalSession } from "@/lib/use-portal-session";
import { isWriteTool, type ToolEvent } from "@/lib/tool-events";
import { VoiceSessionProvider } from "@/components/assistant/voice-session";
import { useSpeaker } from "@/components/assistant/speaker";
import { useParticipantName } from "@/components/assistant/participant-name";
import { StartAudioButton } from "@/components/assistant/start-audio-button";
import { LiveStream } from "@/components/assistant/live-stream";
import { SceneBackdrop } from "@/components/assistant/scene-backdrop";
import { Button, IconButton, StatusChip } from "@/components/portal/primitives";
import { Modal, T_BASE, T_MICRO, T_PANEL, T_STAGE } from "@/components/portal/data";
import { updatePreferences, usePreferences } from "@/lib/preferences";
import { duration } from "@/lib/format";
import { turnCount } from "@/lib/conversation";
import { brand, useCopy, pageTitle } from "@/lib/copy";
import { reportVoiceEvent } from "@/lib/api/voice.server";
import { fetchConversations } from "@/lib/api/activity.server";
import { qk } from "@/lib/query-keys";
import { usePortalReducedMotion } from "@/hooks/use-portal-motion";

export const Route = createFileRoute("/_portal/assistant")({
  head: () => ({
    meta: [
      { title: pageTitle("Assistant") },
      {
        name: "description",
        content:
          "Start a private, encrypted voice conversation with the assistant and see every action it takes on your account.",
      },
      { property: "og:title", content: brand.name },
      {
        property: "og:description",
        content:
          "Private voice support that confirms before it acts, with a live transcript you can keep.",
      },
    ],
  }),
  component: AssistantScreen,
  // The LiveKit bundle is only paid for on this route.
  ssr: false,
});

function AssistantScreen() {
  // full_name from the existing profile-detail query; "You" until it resolves.
  const participantName = useCustomerName();
  return (
    <VoiceSessionProvider participantName={participantName}>
      <AssistantStage />
    </VoiceSessionProvider>
  );
}

function AssistantStage() {
  const copy = useCopy();
  const session = useSessionContext();
  const agent = useAgent();
  const name = useParticipantName();
  const portalSession = usePortalSession();
  const queryClient = useQueryClient();

  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [callId, setCallId] = useState(0);
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const [hadWriteTools, setHadWriteTools] = useState(false);
  // The summary is a dialog now, so it needs a dismissed flag: without one,
  // closing it would immediately reopen on the next render, since the condition
  // that shows it ("a call has finished") stays true until the next call.
  const [summaryDismissed, setSummaryDismissed] = useState(false);

  const connected = session.isConnected;
  // connectionState is the only reliable latch: isConnected oscillates while
  // ICE settles and while the agent joins. Verified pattern from App.tsx.
  const inCall = session.connectionState !== "disconnected";

  // The two-column grid exists only from lg up. Below lg the stage and the
  // transcript stack in one scrolling column (a phone in a voice call has no
  // use for side-by-side). Mirrors Tailwind's default lg breakpoint (64rem).
  const [isLg, setIsLg] = useState(
    () => typeof window !== "undefined" && window.matchMedia("(min-width: 64rem)").matches,
  );
  useEffect(() => {
    const mq = window.matchMedia("(min-width: 64rem)");
    const onChange = (event: MediaQueryListEvent) => setIsLg(event.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  // Reduced motion is honoured explicitly on every JS-driven transition in
  // this scene: styles.css only covers CSS transitions, not Framer Motion.
  // The hook merges the OS media query with the portal preference.
  const reduce = usePortalReducedMotion();

  const orbState: OrbState = toOrbState(agent.state, connected);
  const level = useOrbLevel(agent.microphoneTrack);
  const stateCopy = copy.assistant.state[orbState] ?? copy.assistant.state.disconnected;

  const start = useCallback(async () => {
    if (starting || connected) return;
    setError(null);
    setStarting(true);
    setSummaryDismissed(false);
    setCallId((n) => n + 1);
    void reportVoiceEvent({
      data: { event: "start_session_clicked", details: { surface: "portal" } },
    });
    try {
      await session.start({
        tracks: {
          microphone: { enabled: true, publishOptions: { preConnectBuffer: true } },
          camera: { enabled: false },
          screenShare: { enabled: false },
        },
      });
      setStartedAt(Date.now());
      void reportVoiceEvent({ data: { event: "session_started", details: { surface: "portal" } } });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : copy.assistant.errors.generic);
      void reportVoiceEvent({ data: { event: "session_start_failed", details: {} } });
    } finally {
      setStarting(false);
    }
  }, [starting, connected, session, copy.assistant.errors.generic]);

  const end = useCallback(async () => {
    setError(null);
    await session.end();
    void reportVoiceEvent({ data: { event: "session_ended", details: {} } });
  }, [session]);

  // Any disconnect — End, the agent's end_conversation tool deleting the room,
  // or a dropped network — clears the transient error. The visible restore is
  // already reactive through connectionState. Verified pattern from App.tsx.
  useEffect(() => {
    if (session.connectionState === "disconnected") setError(null);
  }, [session.connectionState]);

  const handleToolEvent = useCallback((event: ToolEvent) => {
    if (isWriteTool(event.name)) setHadWriteTools(true);
  }, []);

  // Post-call reconciliation, in two tiers.
  //  - Every call, write tools or not, produced a session row: the conversation
  //    list must show it, otherwise Activity silently lags behind reality.
  //  - Only a write tool can have changed billing, requests or balances, so the
  //    broad sweep stays gated on that.
  // The worker commits after the call ends, hence the delay.
  const customerId = portalSession?.customerId;
  useEffect(() => {
    if (session.connectionState !== "disconnected" || !startedAt || !customerId) return;
    const timer = window.setTimeout(() => {
      void queryClient.invalidateQueries({ queryKey: ["me", customerId, "conversations"] });
      if (hadWriteTools) void queryClient.invalidateQueries({ queryKey: ["me", customerId] });
    }, 4000);
    return () => window.clearTimeout(timer);
  }, [session.connectionState, startedAt, hadWriteTools, queryClient, customerId]);

  // After the call the server is the only honest source for how many turns it
  // contained: the browser never sees the persisted turn rows. Enabled only
  // once a call has finished, so an idle Assistant tab issues no requests.
  const recap = useQuery({
    queryKey: qk.conversations(customerId ?? "unknown", 1, 0),
    queryFn: () => fetchConversations({ data: { limit: 1, offset: 0 } }),
    enabled: Boolean(customerId) && !inCall && startedAt !== null,
    staleTime: 0,
    refetchInterval: (query) => (query.state.data?.items.length ? false : 2000),
  });
  const lastCall = recap.data?.items[0];

  // The stage column - the orb, its copy, and the controls. Shared verbatim by
  // both layout branches below (desktop grid track and mobile stacked column).
  const stage = (
    <>
      {/* ORB — untouched component, real inputs.
       *
       * `data-orb-anchor` is an explicit contract with <SceneBackdrop>: it
       * measures this box to decide where to stop drawing the constellation,
       * so the clear space follows the orb through every layout — idle vs in
       * call, desktop grid vs mobile column — instead of a hardcoded ellipse
       * drifting off it. */}
      <div data-orb-anchor className="relative flex flex-col items-center">
        <Orb
          state={orbState}
          level={level}
          size={inCall ? ORB_SIZE.call : ORB_SIZE.rest}
          className="transition-[width,height] duration-500"
        />
        <OrbPlinth width={inCall ? ORB_SIZE.call : ORB_SIZE.rest} />
      </div>

      {/* STATE COPY — cross-faded, aria-live so it is announced once. */}
      <div className="min-h-[72px] text-center" aria-live="polite">
        <AnimatePresence mode="wait" initial={false}>
          <motion.div
            key={orbState}
            initial={{ opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            transition={T_BASE}
          >
            <div className="t-title-2 text-ink-1">{stateCopy.label}</div>
            <p className="t-body mt-sp-3 text-ink-4">{stateCopy.detail}</p>
          </motion.div>
        </AnimatePresence>
      </div>

      {/* Pre-call hint. The transcript column is zero-width until a call
          starts, so this lives in the stage column instead of inside
          LiveStream's pre-connect branch. */}
      <AnimatePresence initial={false}>
        {!inCall ? (
          <motion.p
            key="will-appear"
            className="t-caption text-center text-ink-5"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={reduce ? { duration: 0 } : T_MICRO}
          >
            {copy.assistant.stream.willAppear}
          </motion.p>
        ) : null}
      </AnimatePresence>

      {error ? (
        <div
          role="alert"
          className="t-caption max-w-md rounded-r-3 border border-stroke-strong bg-surface-2 px-sp-6 py-sp-5 text-ink-2"
        >
          {error}
        </div>
      ) : null}

      {/* CONTROLS — Start swaps for the call bar at --z-callbar. */}
      <div className="flex min-h-14 items-center gap-sp-5">
        <AnimatePresence mode="wait" initial={false}>
          {!inCall ? (
            <motion.div
              key="start"
              initial={{ opacity: 0, scale: 0.98 }}
              animate={{ opacity: 1, scale: 1 }}
              exit={{ opacity: 0, scale: 0.98 }}
              transition={T_BASE}
            >
              <Button variant="primary" size="lg" onClick={start} disabled={starting}>
                <PhoneCall size={17} strokeWidth={1.5} />
                {starting ? copy.assistant.connecting : copy.assistant.start}
              </Button>
            </motion.div>
          ) : (
            <motion.div
              key="bar"
              initial={{ opacity: 0, scale: 0.98 }}
              animate={{ opacity: 1, scale: 1 }}
              exit={{ opacity: 0, scale: 0.98 }}
              transition={T_BASE}
            >
              <CallBar onEnd={end} />
            </motion.div>
          )}
        </AnimatePresence>
      </div>

      {/* Browsers block autoplay until a gesture: this is how the customer
          hears the assistant. Same component the client-widget uses. */}
      <StartAudioButton label={copy.assistant.enableAudio} />

      {/* The three assurances, in the order a first-time caller worries about
          them: who can hear this, what is being captured, what is kept. The
          third was already true (the worker never persists audio, see
          copy.about.dataBody) and was the one thing the scene never said. */}
      <div className="flex flex-wrap items-center justify-center gap-sp-4">
        <StatusChip tone="outline">
          <LockKeyhole size={12} strokeWidth={1.5} /> {copy.assistant.assurance.encrypted}
        </StatusChip>
        <StatusChip tone="dotted">
          <AudioLines size={12} strokeWidth={1.5} /> {copy.assistant.assurance.audioOnly}
        </StatusChip>
        <StatusChip tone="dashed">
          <MicOff size={12} strokeWidth={1.5} /> {copy.assistant.assurance.noRecording}
        </StatusChip>
      </div>
    </>
  );

  // LIVE STREAM — keyed on callId so each call starts with a clean stack.
  const liveStream = (
    <LiveStream key={callId} participantName={name} onToolEvent={handleToolEvent} />
  );

  return (
    // `relative isolate` so the backdrop's absolute layers are measured against
    // the scene and its z-index cannot escape into the shell. Nothing else in
    // this subtree changed: every component the call depends on - the orb, the
    // controls, the live stream - is untouched, and the backdrop is a sibling
    // painted underneath them.
    <div className="relative isolate flex h-full min-h-0 w-full flex-col">
      <SceneBackdrop inCall={inCall} />

      {/*
        One grid, two states. The stage column always exists; the transcript
        column is a real grid track that animates from 0fr to 1fr, so the orb
        slides left as a consequence of the track resizing rather than being
        translated by hand. That keeps the orb in normal flow - no absolute
        positioning, no transform origin to fight, and the restore on
        disconnect is the same animation run backwards.
      */}
      {isLg ? (
        <motion.div
          layout
          className="relative z-10 grid min-h-0 flex-1 items-center gap-sp-8 lg:gap-sp-10"
          animate={{
            gridTemplateColumns: inCall
              ? "minmax(0,0.85fr) minmax(0,1.15fr)"
              : "minmax(0,1fr) minmax(0,0fr)",
          }}
          transition={reduce ? { duration: 0 } : T_STAGE}
        >
          {/* Column 1 - the stage: orb, state copy, controls. Always mounted. */}
          <motion.div layout className="flex min-h-0 flex-col items-center justify-center gap-sp-7">
            {stage}
          </motion.div>

          {/* Column 2 - the transcript. Overflow lives here and nowhere else. */}
          <div className="flex h-full min-h-0 items-center justify-center overflow-hidden">
            <AnimatePresence initial={false}>
              {inCall ? (
                <motion.div
                  key="transcript"
                  className="flex h-full max-h-full min-h-0 w-full flex-col overflow-y-auto"
                  initial={{ opacity: 0, x: 12 }}
                  animate={{ opacity: 1, x: 0 }}
                  exit={{ opacity: 0, x: 12 }}
                  transition={reduce ? { duration: 0 } : T_PANEL}
                >
                  {/*
                    VERTICAL CENTRING, VIA AUTO MARGINS — NOT justify-center.

                    The stack used to start at the top of this column, so the
                    first turns of a call sat in the top corner of a tall empty
                    rectangle and every new turn pushed the conversation further
                    from the eye. Centring it puts the live exchange in the
                    middle of the panel, level with the orb, and lets the block
                    grow symmetrically around that line as turns arrive.

                    `my-auto` rather than `justify-center` on the scroller: a
                    centred flex container whose content overflows clips the
                    OVERFLOWING TOP and makes it unreachable by scrolling — the
                    oldest turns would be unrecoverable in exactly the case
                    where the caller most wants them. Auto margins collapse to
                    zero once the content is taller than the box, so the same
                    one rule gives centring while it fits and a correct scroll
                    once it does not.
                  */}
                  <div className="my-auto w-full shrink-0">{liveStream}</div>
                </motion.div>
              ) : null}
            </AnimatePresence>
          </div>
        </motion.div>
      ) : (
        // Below lg: plain stacked column. The whole thing scrolls as one
        // region; pb-20 clears the mobile tabbar, lg:pb-0 is a no-op here.
        <div className="relative z-10 flex min-h-0 flex-1 flex-col items-center justify-center gap-sp-7 overflow-y-auto pb-20 lg:pb-0">
          {stage}
          {inCall ? liveStream : null}
        </div>
      )}

      {/* SUMMARY — real duration from server, real turn count from recap query.
          It used to be a card wedged under the stage, where it competed with
          the orb for the middle of the screen and could be missed entirely on a
          short viewport. A finished call is an EVENT: it takes the centre, puts
          the scene out of focus behind it, and is dismissed deliberately. */}
      <Modal
        open={!inCall && startedAt !== null && !summaryDismissed}
        onClose={() => setSummaryDismissed(true)}
        title={copy.assistant.summary.title}
        subtitle={copy.assistant.summary.subtitle}
        footer={
          <Button variant="primary" onClick={() => setSummaryDismissed(true)}>
            {copy.assistant.summary.dismiss}
          </Button>
        }
      >
        <div className="grid grid-cols-2 gap-sp-6">
          <MetricPair
            label={copy.assistant.summary.duration}
            value={
              lastCall?.duration_seconds != null
                ? duration(lastCall.duration_seconds)
                : duration((Date.now() - (startedAt ?? Date.now())) / 1000)
            }
          />
          <MetricPair
            label={copy.assistant.summary.turns}
            value={
              lastCall ? String(turnCount(lastCall.turns)) : copy.assistant.summary.turnsPending
            }
          />
        </div>
        <p className="t-caption mt-sp-6 text-ink-4">{copy.assistant.summary.savedNote}</p>
      </Modal>
    </div>
  );
}

/**
 * The in-call control bar.
 *
 * It carried two controls — microphone and End — which left the two most common
 * mid-call needs with no answer on screen: silencing the assistant when someone
 * walks into the room, and reading along when a word does not come through.
 * Four controls now, End in the middle where it has always been, inputs on one
 * side and outputs on the other:
 *
 *     [ mic ]  [ captions ]   End   [ speaker ]
 *
 * EVERY ONE OF THEM IS REAL. The microphone publishes or unpublishes the track;
 * captions write the same preference the Preferences screen owns and which
 * LiveStream already reads; the speaker drives RoomAudioRenderer's `muted` prop
 * through the session provider.
 *
 * There is deliberately NO keyboard/text control, even though the reference
 * layout has one. The agent-worker has no text-input path — no `lk.chat` topic
 * handler, no text-enabled room input — so a keyboard button would open a box
 * that sends into nothing. A control that looks like a feature and is not is
 * worse than a missing one.
 */
function CallBar({ onEnd }: { onEnd: () => void }) {
  const copy = useCopy();
  const { microphoneToggle } = useInputControls();
  const speaker = useSpeaker();
  const { captions } = usePreferences();
  const micMuted = !microphoneToggle.enabled;

  return (
    <div className="z-callbar flex items-center gap-sp-3 rounded-r-5 border border-stroke-default bg-surface-2 p-sp-3 shadow-elev-3">
      <IconButton
        label={micMuted ? copy.assistant.controls.unmute : copy.assistant.controls.mute}
        aria-pressed={micMuted}
        onClick={() => void microphoneToggle.toggle()}
        className={micMuted ? "border-stroke-strong bg-surface-4 text-ink-1" : undefined}
      >
        {micMuted ? <MicOff size={16} strokeWidth={1.5} /> : <Mic size={16} strokeWidth={1.5} />}
      </IconButton>

      <IconButton
        label={captions ? copy.assistant.controls.captionsOff : copy.assistant.controls.captionsOn}
        aria-pressed={captions}
        onClick={() => updatePreferences({ captions: !captions })}
        className={captions ? "border-stroke-strong bg-surface-4 text-ink-1" : undefined}
      >
        {captions ? (
          <Captions size={16} strokeWidth={1.5} />
        ) : (
          <CaptionsOff size={16} strokeWidth={1.5} />
        )}
      </IconButton>

      <Button variant="danger" size="sm" onClick={onEnd}>
        <PhoneOff size={15} strokeWidth={1.5} />
        {copy.assistant.end}
      </Button>

      <IconButton
        label={
          speaker.muted ? copy.assistant.controls.speakerOn : copy.assistant.controls.speakerOff
        }
        aria-pressed={speaker.muted}
        onClick={speaker.toggle}
        className={speaker.muted ? "border-stroke-strong bg-surface-4 text-ink-1" : undefined}
      >
        {speaker.muted ? (
          <VolumeX size={16} strokeWidth={1.5} />
        ) : (
          <Volume2 size={16} strokeWidth={1.5} />
        )}
      </IconButton>
    </div>
  );
}

function MetricPair({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-r-3 border border-stroke-subtle bg-surface-2 p-sp-5">
      <div className="t-micro-2 text-ink-5">{label}</div>
      <div className="t-metric-m mt-sp-3 text-ink-1">{value}</div>
    </div>
  );
}
