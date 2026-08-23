/**
 * activity.server.ts — server functions for conversations and callbacks.
 *
 * Paged endpoints return a `{ total, limit, offset, items }` object. The
 * frontend's `Pagination` component needs all three to render page indicators.
 * Non-paged endpoints (details, transcripts) return the single item directly.
 *
 * Requests live in `requests.server.ts`, not here. This module used to export a
 * second `fetchRequests`/`RequestItem` pair with a different shape — a `glpi_id`
 * the projection never returns, a `status` typed as a bare string — which nothing
 * imported. Two sources for one surface means an edit to the wrong one silently
 * does nothing, so the unused pair was removed rather than kept in sync.
 * `Paged<T>` stays here because billing, notifications and requests all borrow it.
 */

import { createServerFn } from "@tanstack/react-start";
import { z } from "zod";
import { businessApi } from "./business-api";
import { authedMiddleware } from "./middleware";

export type Paged<T> = { total: number; limit: number; offset: number; items: T[] };

export type ConversationSummary = {
  session_id: string;
  channel: string;
  started_at: string | null;
  ended_at: string | null;
  duration_seconds: number | null;
  disposition: string | null;
  /**
   * A count, not a transcript. The detail endpoint reuses this name for a
   * ConversationTurn[] array - route through lib/conversation.ts (turnCount /
   * turnLines) so the two shapes are never confused at a call site.
   */
  turns: number;
};

export type ConversationTurn = {
  index: number;
  speaker: "caller" | "agent";
  agent: string | null;
  language: string | null;
  text: string | null;
  at: string | null;
};

export type ConversationDetail = Omit<ConversationSummary, "turns"> & {
  turns: ConversationTurn[];
};

export type CallbackItem = {
  scheduled_time: string | null;
  preferred_window: string | null;
  status: string;
  reason: string | null;
  completed_at: string | null;
};

export const fetchConversations = createServerFn({ method: "GET" })
  .middleware([authedMiddleware])
  .validator(
    z.object({
      limit: z.number().int().min(1).max(50).default(10),
      offset: z.number().int().min(0).default(0),
    }),
  )
  .handler(({ data }) =>
    businessApi<Paged<ConversationSummary>>(
      `/api/v1/me/conversations?limit=${data.limit}&offset=${data.offset}`,
      {},
    ),
  );

export const fetchConversation = createServerFn({ method: "GET" })
  .middleware([authedMiddleware])
  .validator(z.object({ sessionId: z.string().uuid() }))
  .handler(({ data }) =>
    businessApi<ConversationDetail>(
      `/api/v1/me/conversations/${encodeURIComponent(data.sessionId)}`,
      {},
    ),
  );

export const fetchCallbacks = createServerFn({ method: "GET" })
  .middleware([authedMiddleware])
  .validator(
    z.object({
      limit: z.number().int().min(1).max(50).default(20),
      offset: z.number().int().min(0).default(0),
    }),
  )
  .handler(({ data }) =>
    businessApi<Paged<CallbackItem>>(
      `/api/v1/me/callbacks?limit=${data.limit}&offset=${data.offset}`,
      {},
    ),
  );
