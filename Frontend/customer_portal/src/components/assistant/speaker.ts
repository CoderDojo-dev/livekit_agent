import { createContext, useContext } from "react";

/**
 * components/assistant/speaker.ts — the audio OUTPUT switch.
 *
 * Its own module for the same reason participant-name.ts is: a context, its
 * provider and its hook are not components, and exporting them beside one
 * breaks react-refresh's fast reload for the whole file. Same shape, same file
 * naming, no default export.
 *
 * `RoomAudioRenderer` has always accepted a `muted` prop; the portal simply
 * pinned it to `false`, so there was no way to silence the assistant short of
 * ending the call or reaching for the operating system. The state is owned by
 * VoiceSessionProvider, which is where the renderer is mounted, and read by the
 * call bar four components away — which is what this context is for.
 *
 * This mutes what YOU HEAR. The microphone toggle beside it in the call bar
 * mutes what the ASSISTANT hears. They are deliberately independent: silencing
 * your speaker while you keep talking is an ordinary thing to do in a room with
 * other people in it.
 */
export type SpeakerState = { muted: boolean; toggle: () => void };

const SpeakerContext = createContext<SpeakerState>({ muted: false, toggle: () => {} });

export const useSpeaker = () => useContext(SpeakerContext);
export const SpeakerProvider = SpeakerContext.Provider;
