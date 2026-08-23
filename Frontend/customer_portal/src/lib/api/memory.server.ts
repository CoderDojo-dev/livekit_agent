/**
 * memory.server.ts — the customer's controls over cross-call assistant memory.
 *
 * Two facts the screen must keep apart, because conflating them is how a privacy
 * control ends up feeling broken:
 *
 *   - `conversationsRemembered` / `lastConversationAt` are CONVERSATION MEMORY.
 *     Resetting clears them, and the assistant genuinely starts the next call
 *     from nothing.
 *   - `openRequests` / `openClaims` are LIVE ACCOUNT STATE. Resetting does not
 *     touch them, and must not: a customer who asks us to forget the
 *     conversation has not asked us to lose their complaint.
 *
 * Reset is a watermark on the server, not a delete. Transcripts, the audit
 * ledger and the retention schedule are governed by consent and by law rather
 * than by a button, and a control that claimed to erase them would be the
 * dishonest kind of privacy feature. The screen says so in as many words.
 */

import { createServerFn } from "@tanstack/react-start";
import { z } from "zod";
import { businessApi } from "./business-api";
import { authedMiddleware } from "./middleware";

export type MemoryState = {
  enabled: boolean;
  cleared_at: string | null;
  conversations_remembered: number;
  last_conversation_at: string | null;
  /** Live account state — deliberately unaffected by a reset. */
  open_requests: number;
  open_claims: number;
};

export const fetchMemory = createServerFn({ method: "GET" })
  .middleware([authedMiddleware])
  .handler(() => businessApi<MemoryState>("/api/v1/me/memory", {}));

export const setMemoryEnabled = createServerFn({ method: "POST" })
  .middleware([authedMiddleware])
  .validator(z.object({ enabled: z.boolean() }))
  .handler(({ data }) =>
    businessApi<{ memory_enabled: boolean; changed: boolean }>("/api/v1/me/memory", {
      method: "PUT",
      body: { enabled: data.enabled },
    }),
  );

export const resetMemory = createServerFn({ method: "POST" })
  .middleware([authedMiddleware])
  .handler(() =>
    businessApi<{ cleared_at: string; memory_available: boolean }>("/api/v1/me/memory/reset", {
      method: "POST",
    }),
  );
