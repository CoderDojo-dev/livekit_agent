import { useMemo, useState } from "react";
import { createFileRoute, useNavigate } from "@tanstack/react-router";
import { usePortalSession } from "@/lib/use-portal-session";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  AudioLines,
  Bell,
  CalendarClock,
  Clock,
  Inbox,
  MessageSquare,
  MessagesSquare,
  PhoneCall,
  Search,
  type LucideIcon,
} from "lucide-react";
import { brand, useCopy, pageTitle, personaLabel, type Deck } from "@/lib/copy";
import { qk } from "@/lib/query-keys";
import {
  fetchCallbacks,
  fetchConversation,
  fetchConversations,
  type CallbackItem,
  type ConversationSummary,
  type ConversationTurn,
} from "@/lib/api/activity.server";
import { fetchRequests, type RequestItem } from "@/lib/api/requests.server";
import { fetchNotifications, type NotificationItem } from "@/lib/api/notifications.server";
import { REQUEST_TONE } from "@/lib/request-status";
import { dateTime, duration, relative } from "@/lib/format";
import { cadenceTicks, turnCount, turnLines } from "@/lib/conversation";
import {
  Button,
  Card,
  Divider,
  IconFrame,
  SearchField,
  SectionLabel,
  StatusChip,
} from "@/components/portal/primitives";
import {
  AnimatedTabs,
  DataSection,
  ErrorState,
  InteractiveRow,
  MetricTile,
  PageSection,
  Pagination,
  Panel,
  RowChevron,
  SkeletonList,
  SkeletonMetric,
} from "@/components/portal/data";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/_portal/activity")({
  head: () => ({
    meta: [
      { title: pageTitle("Activity") },
      {
        name: "description",
        content:
          "Every conversation, request, and callback between you and the assistant, with transcripts and what changed.",
      },
      { property: "og:title", content: brand.name },
      {
        property: "og:description",
        content: "Revisit any conversation and see exactly what the assistant did.",
      },
    ],
  }),
  component: ActivityScreen,
});

const PAGE_SIZE = 10;
const FULL_LIMIT = 50;
const NOTIF_PAGE_SIZE = 10;

/* Holds the deck KEY, not the label: this array is built at import time, and the
   customer's language is not known until render. */
const TABS = [
  { id: "all", labelKey: "all" },
  { id: "conversation", labelKey: "conversations" },
  { id: "request", labelKey: "requests" },
  { id: "callback", labelKey: "callbacks" },
] as const;

const KIND_ICON: Record<ListItem["kind"], LucideIcon> = {
  conversation: AudioLines,
  request: Inbox,
  callback: PhoneCall,
};

/* The three notification channels, as glyphs. The tray in the topbar and this
 * list are the only two places a channel is named; the glyph makes the column
 * scannable without repeating the word on every row. */
const CHANNEL_ICON: Record<NotificationItem["channel"], LucideIcon> = {
  sms: MessageSquare,
  whatsapp: MessagesSquare,
  email: Bell,
};

const CALLBACK_TONE: Record<CallbackItem["status"], "solid" | "outline" | "dashed" | "muted"> = {
  pending: "dashed",
  completed: "outline",
  cancelled: "muted",
};

const NOTIFICATION_TONE: Record<
  NotificationItem["status"],
  "solid" | "outline" | "dashed" | "muted"
> = {
  queued: "dashed",
  sent: "outline",
  failed: "muted",
};

type ListItem = {
  kind: "conversation" | "request" | "callback";
  id: string;
  title: string;
  caption: string;
  at: string | null;
  conversation?: ConversationSummary;
  request?: RequestItem;
  callback?: CallbackItem;
};

type Selection =
  | { kind: "conversation"; sessionId: string }
  | { kind: "request"; item: RequestItem }
  | { kind: "callback"; item: CallbackItem };

function requestTitle(item: RequestItem, copy: Deck): string {
  return item.subject ?? copy.labels.requestCategory[item.category] ?? item.category;
}

/*
  Turn-density bar. Renders one real metric - this conversation's turn count as
  a proportion of the busiest conversation in the loaded page. No synthetic
  data, no per-turn timing (the list endpoint does not return any). Pure CSS,
  no charting dependency: at this size a div is the correct implementation.
*/
function TurnDensity({ turns, max }: { turns: number; max: number }) {
  const copy = useCopy();
  const ratio = max > 0 ? Math.min(turns / max, 1) : 0;
  return (
    <div
      className="h-1 w-full overflow-hidden rounded-r-0 bg-surface-3"
      role="img"
      aria-label={`${turns} ${copy.activity.turns}`}
    >
      <div
        className="h-full bg-ink-4 transition-[width] duration-500 ease-[cubic-bezier(0.22,1,0.36,1)]"
        style={{ width: `${ratio * 100}%` }}
      />
    </div>
  );
}

/*
  Conversation cadence — the one chart on this screen, and only where the data
  can pay for it.

  The list endpoint returns a turn COUNT and nothing else, so the rows keep
  their density bar. The detail endpoint returns the turns themselves, each
  with a speaker and an `at`, which is real per-turn timing: a tick per turn,
  positioned by when it happened, agent above the line and caller below. That
  is the conversation's actual rhythm, not a decoration.

  Two honest modes. When every turn carries a usable timestamp and the
  conversation spans more than an instant, ticks sit at their real time
  offsets. When they do not, the ticks fall back to turn ORDER and the label
  says so - the sequence is still real data, only the timing is unknown.

  Pure CSS, like TurnDensity above: percentages make it responsive for free,
  and no charting dependency enters the bundle for 24px of height.
*/
function ConversationCadence({ lines }: { lines: ConversationTurn[] }) {
  const copy = useCopy();
  const { ticks, timed } = useMemo(() => cadenceTicks(lines), [lines]);
  // One tick is a dot, not a rhythm. Below two turns the strip says nothing the
  // "turns" tile has not already said, so it does not render at all.
  if (ticks.length < 2) return null;

  const agentTurns = ticks.filter((tick) => tick.agent).length;
  const callerTurns = ticks.length - agentTurns;

  return (
    <div>
      <div className="flex items-baseline justify-between gap-sp-5">
        <span className="t-micro-2 text-ink-5">{copy.activity.cadence.label}</span>
        <span className="t-micro-2 text-ink-5">
          {copy.activity.cadence.split(agentTurns, callerTurns)}
        </span>
      </div>
      <div
        className="relative mt-sp-4 h-6 w-full"
        role="img"
        aria-label={`${
          timed ? copy.activity.cadence.overTime : copy.activity.cadence.inSequence
        }. ${copy.activity.cadence.describe(ticks.length, agentTurns, callerTurns)}`}
      >
        {/* The axis. A hairline, because the ticks are the data. */}
        <span
          aria-hidden="true"
          className="absolute inset-x-0 top-1/2 h-px -translate-y-1/2 bg-stroke-subtle"
        />
        {ticks.map((tick, index) => (
          <span
            key={index}
            aria-hidden="true"
            className={cn(
              "absolute w-px -translate-x-1/2",
              tick.agent ? "bottom-1/2 h-[9px] bg-ink-2" : "top-1/2 h-[7px] bg-ink-4",
            )}
            style={{ left: `${tick.x * 100}%` }}
          />
        ))}
      </div>
    </div>
  );
}

function requestCaption(item: RequestItem, copy: Deck): string {
  return copy.labels.requestCategory[item.category] ?? item.category;
}

function toItems(
  conversations: ConversationSummary[],
  requests: RequestItem[],
  callbacks: CallbackItem[],
  copy: Deck,
): ListItem[] {
  const rows: ListItem[] = [
    ...conversations.map((c) => ({
      kind: "conversation" as const,
      id: c.session_id,
      title: copy.labels.channel[c.channel as keyof typeof copy.labels.channel] ?? c.channel,
      caption: c.disposition
        ? (copy.labels.disposition[c.disposition as keyof typeof copy.labels.disposition] ??
          c.disposition)
        : `${turnCount(c.turns)} ${copy.activity.turns}`,
      at: c.started_at,
      conversation: c,
    })),
    ...requests.map((r) => ({
      kind: "request" as const,
      id: r.reference,
      title: requestTitle(r, copy),
      caption: requestCaption(r, copy),
      at: r.created_at,
      request: r,
    })),
    ...callbacks.map((cb, i) => ({
      kind: "callback" as const,
      id: cb.scheduled_time ?? `${cb.reason ?? "callback"}-${i}`,
      title:
        copy.labels.callbackStatus[cb.status as keyof typeof copy.labels.callbackStatus] ??
        cb.status,
      caption: cb.reason ?? "—",
      at: cb.scheduled_time,
      callback: cb,
    })),
  ];
  return rows.sort((a, b) => {
    const ta = a.at ? new Date(a.at).getTime() : -Infinity;
    const tb = b.at ? new Date(b.at).getTime() : -Infinity;
    return tb - ta;
  });
}

function selectionFor(item: ListItem): Selection {
  if (item.conversation) return { kind: "conversation", sessionId: item.conversation.session_id };
  if (item.request) return { kind: "request", item: item.request };
  return { kind: "callback", item: item.callback! };
}

function ConversationBody({ sessionId }: { sessionId: string }) {
  const copy = useCopy();
  const session = usePortalSession();
  const query = useQuery({
    queryKey: qk.conversation(session?.customerId ?? "unknown", sessionId),
    queryFn: () => fetchConversation({ data: { sessionId } }),
    staleTime: 30_000,
  });

  if (query.isPending) {
    return <SkeletonList rows={4} />;
  }

  if (query.isError || !query.data) {
    return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  }

  const detail = query.data;

  return (
    <>
      <SectionLabel
        right={
          detail.disposition ? (
            <StatusChip tone="outline">
              {copy.labels.disposition[
                detail.disposition as keyof typeof copy.labels.disposition
              ] ?? detail.disposition}
            </StatusChip>
          ) : null
        }
      >
        {copy.labels.channel[detail.channel as keyof typeof copy.labels.channel] ?? detail.channel}
      </SectionLabel>
      <dl className="mt-sp-6 grid grid-cols-3 gap-sp-4">
        {[
          [copy.activity.when, dateTime(detail.started_at)],
          [copy.activity.duration, duration(detail.duration_seconds)],
          [copy.activity.turns, String(turnCount(detail.turns))],
        ].map(([k, v]) => (
          <div key={k} className="rounded-r-2 border border-stroke-subtle bg-surface-2 p-sp-5">
            <dt className="t-micro-2 text-ink-5">{k}</dt>
            <dd className="t-mono mt-sp-2 text-ink-1">{v}</dd>
          </div>
        ))}
      </dl>

      {turnLines(detail).length > 1 && (
        <div className="mt-sp-7">
          <ConversationCadence lines={turnLines(detail)} />
        </div>
      )}

      {turnLines(detail).length > 0 && (
        <>
          <Divider className="my-sp-7" />
          <div className="t-micro text-ink-4">{copy.activity.transcript}</div>
          <div className="mt-sp-6 space-y-sp-6">
            {turnLines(detail).map((line, turnIndex) => {
              // Persona label from the persisted active_agent; a raw
              // identifier must never reach the screen.
              const persona = personaLabel(line.agent);
              const isAgentTurn = line.speaker === "agent";
              const previousAgent = detail.turns
                .slice(0, turnIndex)
                .reverse()
                .find((t) => t.speaker === "agent");
              const previousPersona = previousAgent ? personaLabel(previousAgent.agent) : undefined;
              // A one-line divider replaces repeating the persona on every
              // bubble when it changes between consecutive agent turns.
              const showDivider = isAgentTurn && !!previousAgent && previousPersona !== persona;
              return (
                <div key={line.index}>
                  {showDivider ? (
                    <div className="mb-sp-6 flex items-center gap-sp-4" aria-hidden="true">
                      <span className="t-micro-2 text-ink-5">
                        {copy.assistant.tools.nowWith(persona)}
                      </span>
                      <span className="h-px flex-1 bg-stroke-subtle" />
                    </div>
                  ) : null}
                  <div className="t-micro-2 mb-sp-3 flex gap-sp-4 text-ink-5">
                    <span>{copy.labels.speaker[line.speaker] ?? line.speaker}</span>
                    <span className="t-mono-s">{dateTime(line.at)}</span>
                  </div>
                  {/* Two speakers, two treatments, no colour: the assistant
                      speaks from a raised surface behind a leading rule, and
                      you speak in plain ink on the page. That is enough to
                      read a transcript by shape rather than by re-reading the
                      label above every paragraph. */}
                  <p
                    className={cn(
                      "t-body",
                      isAgentTurn
                        ? "rounded-r-2 border-s-2 border-stroke-strong bg-surface-2 px-sp-5 py-sp-4 text-ink-1"
                        : "ps-sp-5 text-ink-3",
                    )}
                  >
                    {line.text ?? copy.common.notApplicable}
                  </p>
                </div>
              );
            })}
          </div>
        </>
      )}
    </>
  );
}

function RequestBody({ item }: { item: RequestItem }) {
  const copy = useCopy();
  return (
    <>
      <SectionLabel
        right={
          <StatusChip tone={REQUEST_TONE[item.status]}>
            {copy.labels.requestStatus[item.status] ?? item.status}
          </StatusChip>
        }
      >
        <span className="t-mono">{item.reference}</span>
      </SectionLabel>
      <h3 className="t-title-2 mt-sp-6 text-ink-1">{requestTitle(item, copy)}</h3>
      <Divider className="my-sp-7" />
      <dl className="grid grid-cols-2 gap-sp-4">
        {[
          [copy.requests.category, requestCaption(item, copy)],
          [
            copy.requests.priority,
            item.priority ? (copy.labels.priority[item.priority] ?? item.priority) : "—",
          ],
          [copy.requests.created, dateTime(item.created_at)],
          [copy.requests.updated, dateTime(item.updated_at)],
        ].map(([k, v]) => (
          <div key={k} className="rounded-r-2 border border-stroke-subtle bg-surface-2 p-sp-5">
            <dt className="t-micro-2 text-ink-5">{k}</dt>
            <dd className="t-body-strong mt-sp-2 text-ink-1">{v}</dd>
          </div>
        ))}
      </dl>
      <Divider className="my-sp-7" />
      <div className="t-micro text-ink-4">{copy.requests.timeline}</div>
      <ol className="mt-sp-6 space-y-sp-6">
        <li className="flex items-baseline gap-sp-5">
          <span className="h-2 w-2 shrink-0 translate-y-[-2px] rounded-full bg-n-11" />
          <div className="min-w-0">
            <div className="t-ui text-ink-2">{copy.labels.requestStatus.open}</div>
            <div className="t-mono-s mt-sp-1 text-ink-5">{dateTime(item.created_at)}</div>
          </div>
        </li>
        {item.updated_at ? (
          <li className="flex items-baseline gap-sp-5">
            <span className="h-2 w-2 shrink-0 translate-y-[-2px] rounded-full bg-n-11" />
            <div className="min-w-0">
              <div className="t-ui text-ink-2">
                {copy.labels.requestStatus[item.status] ?? item.status}
              </div>
              <div className="t-mono-s mt-sp-1 text-ink-5">{dateTime(item.updated_at)}</div>
            </div>
          </li>
        ) : null}
      </ol>
    </>
  );
}

function CallbackBody({ item }: { item: CallbackItem }) {
  const copy = useCopy();
  const status = item.status as "pending" | "completed" | "cancelled";
  return (
    <>
      <SectionLabel
        right={
          <StatusChip tone={CALLBACK_TONE[status] ?? "muted"}>
            {copy.labels.callbackStatus[status] ?? item.status}
          </StatusChip>
        }
      >
        {copy.activity.tabs.callbacks}
      </SectionLabel>
      <Divider className="mt-sp-7" />
      <dl className="mt-sp-7 grid grid-cols-2 gap-sp-4">
        {[
          [copy.activity.callbackTime, dateTime(item.scheduled_time)],
          [copy.activity.callbackWindow, item.preferred_window ?? copy.common.notApplicable],
          [copy.requests.category, item.reason ?? copy.common.notApplicable],
        ].map(([k, v]) => (
          <div key={k} className="rounded-r-2 border border-stroke-subtle bg-surface-2 p-sp-5">
            <dt className="t-micro-2 text-ink-5">{k}</dt>
            <dd className="t-body-strong mt-sp-2 text-ink-1">{v}</dd>
          </div>
        ))}
      </dl>
    </>
  );
}

function ActivityScreen() {
  const copy = useCopy();
  const navigate = useNavigate();
  const [tab, setTab] = useState<(typeof TABS)[number]["id"]>("all");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(0);
  const [selected, setSelected] = useState<Selection | null>(null);
  const [secondaryTab, setSecondaryTab] = useState<"calls" | "messages">("calls");
  const [notifPage, setNotifPage] = useState(0);
  const session = usePortalSession();
  const cid = session?.customerId ?? "unknown";
  const searching = query.trim() !== "";
  const pagedKind = tab === "conversation" || tab === "request";
  const limit = pagedKind ? PAGE_SIZE : FULL_LIMIT;
  const offset = pagedKind ? page * PAGE_SIZE : 0;

  const heroQuery = useQuery({
    queryKey: qk.conversations(cid, 1, 0),
    queryFn: () => fetchConversations({ data: { limit: 1, offset: 0 } }),
    staleTime: 30_000,
  });
  const conversationsQuery = useQuery({
    queryKey: qk.conversations(cid, limit, offset),
    queryFn: () => fetchConversations({ data: { limit, offset } }),
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });
  const requestsQuery = useQuery({
    queryKey: qk.requests(cid, undefined, limit, offset),
    queryFn: () => fetchRequests({ data: { status: undefined, limit, offset } }),
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });
  const callbacksQuery = useQuery({
    queryKey: qk.callbacks(cid, 20, 0),
    queryFn: () => fetchCallbacks({ data: { limit: 20, offset: 0 } }),
    staleTime: 30_000,
  });
  const notificationsQuery = useQuery({
    queryKey: qk.notifications(cid, NOTIF_PAGE_SIZE, notifPage * NOTIF_PAGE_SIZE),
    queryFn: () =>
      fetchNotifications({ data: { limit: NOTIF_PAGE_SIZE, offset: notifPage * NOTIF_PAGE_SIZE } }),
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });

  const hero = heroQuery.data?.items?.[0];

  /*
   * The hero cadence needs per-turn data, which only the detail endpoint has.
   * It shares its cache key with the panel below, so opening the same
   * conversation is instant afterwards rather than a second round trip.
   * `enabled` keeps it off the wire until there is a conversation to describe.
   */
  const heroDetailQuery = useQuery({
    queryKey: qk.conversation(cid, hero?.session_id ?? "none"),
    queryFn: () => fetchConversation({ data: { sessionId: hero!.session_id } }),
    enabled: Boolean(hero?.session_id),
    staleTime: 30_000,
  });
  const heroLines = turnLines(heroDetailQuery.data);

  const byTab = useMemo(() => {
    const rows = toItems(
      conversationsQuery.data?.items ?? [],
      requestsQuery.data?.items ?? [],
      callbacksQuery.data?.items ?? [],
      copy,
    );
    return tab === "all" ? rows : rows.filter((r) => r.kind === tab);
  }, [tab, conversationsQuery.data, requestsQuery.data, callbacksQuery.data, copy]);

  const searched = useMemo(() => {
    const trimmed = query.trim().toLowerCase();
    if (trimmed === "") return byTab;
    return byTab.filter((r) => (r.title + " " + r.caption).toLowerCase().includes(trimmed));
  }, [byTab, query]);

  const rows = useMemo(() => {
    const start = page * PAGE_SIZE;
    return searched.slice(start, start + PAGE_SIZE);
  }, [searched, page]);

  // Largest turn count on the loaded page, for the per-row density bar. The
  // bar rescales as you paginate: honest for a comparative glance within a
  // page, and the list endpoint provides no global max.
  const maxTurns = useMemo(
    () => rows.reduce((m, r) => Math.max(m, turnCount(r.conversation?.turns)), 0),
    [rows],
  );

  const counts: Record<(typeof TABS)[number]["id"], number> = {
    all:
      (conversationsQuery.data?.total ?? 0) +
      (requestsQuery.data?.total ?? 0) +
      (callbacksQuery.data?.items.length ?? 0),
    conversation: conversationsQuery.data?.total ?? 0,
    request: requestsQuery.data?.total ?? 0,
    callback: callbacksQuery.data?.items.length ?? 0,
  };

  const paginationTotal =
    tab === "conversation"
      ? searching
        ? searched.length
        : (conversationsQuery.data?.total ?? searched.length)
      : tab === "request"
        ? searching
          ? searched.length
          : (requestsQuery.data?.total ?? searched.length)
        : searched.length;

  const state = {
    isPending: conversationsQuery.isPending || requestsQuery.isPending || callbacksQuery.isPending,
    isFetching:
      conversationsQuery.isFetching || requestsQuery.isFetching || callbacksQuery.isFetching,
    error: conversationsQuery.error ?? requestsQuery.error ?? callbacksQuery.error,
  };

  const retry = () =>
    void Promise.allSettled([
      conversationsQuery.refetch(),
      requestsQuery.refetch(),
      callbacksQuery.refetch(),
    ]);

  const empty = searching
    ? {
        title: copy.empty.filtered.title,
        body: copy.empty.filtered.body,
        icon: Search,
        action: (
          <Button
            variant="secondary"
            onClick={() => {
              setQuery("");
              setPage(0);
            }}
          >
            {copy.empty.filtered.action}
          </Button>
        ),
      }
    : tab === "request"
      ? {
          title: copy.requests.empty.title,
          body: copy.requests.empty.body,
          icon: Inbox,
          action: (
            <Button variant="secondary" onClick={() => setTab("all")}>
              {copy.requests.empty.action}
            </Button>
          ),
        }
      : tab === "callback"
        ? {
            title: copy.empty.callbacks.title,
            body: copy.empty.callbacks.body,
            icon: PhoneCall,
          }
        : {
            title: copy.empty.activityA.title,
            body: copy.empty.activityA.body,
            icon: AudioLines,
            action: (
              <Button variant="primary" onClick={() => void navigate({ to: "/assistant" })}>
                {copy.empty.activityA.action}
              </Button>
            ),
          };

  const panelTitle =
    selected?.kind === "request"
      ? selected.item.reference
      : selected?.kind === "callback"
        ? (copy.labels.callbackStatus[
            selected.item.status as keyof typeof copy.labels.callbackStatus
          ] ?? selected.item.status)
        : copy.activity.tabs.conversations;

  return (
    <div className="space-y-sp-9">
      {heroQuery.isPending ? (
        <PageSection label={copy.activity.heroLabel} index={0}>
          <Card>
            <div className="grid gap-sp-6 sm:grid-cols-2 lg:grid-cols-3">
              <SkeletonMetric />
              <SkeletonMetric />
              <SkeletonMetric />
            </div>
          </Card>
        </PageSection>
      ) : hero ? (
        <PageSection
          index={0}
          label={copy.activity.heroLabel}
          right={
            hero.disposition ? (
              <StatusChip tone="outline">
                {copy.labels.disposition[
                  hero.disposition as keyof typeof copy.labels.disposition
                ] ?? hero.disposition}
              </StatusChip>
            ) : undefined
          }
        >
          <Card>
            <div className="grid gap-sp-6 sm:grid-cols-2 lg:grid-cols-3">
              <MetricTile
                icon={CalendarClock}
                label={copy.activity.when}
                value={dateTime(hero.started_at)}
              />
              <MetricTile
                icon={Clock}
                label={copy.activity.duration}
                value={duration(hero.duration_seconds)}
              />
              <MetricTile
                icon={MessagesSquare}
                label={copy.activity.turns}
                value={String(turnCount(hero.turns))}
              />
            </div>
            {/* Between the tiles and the action, at the tiles' own rhythm
                (sp-7 above, sp-7 below): the strip reads as part of the metric
                block rather than a widget bolted onto the card. */}
            {heroLines.length > 1 ? (
              <div className="mt-sp-7">
                <ConversationCadence lines={heroLines} />
              </div>
            ) : null}
            <div className="mt-sp-7">
              <Button
                variant="primary"
                onClick={() => setSelected({ kind: "conversation", sessionId: hero.session_id })}
              >
                <AudioLines size={15} strokeWidth={1.5} />
                {copy.activity.open}
              </Button>
            </div>
          </Card>
        </PageSection>
      ) : null}

      <div className="flex flex-wrap items-center gap-sp-5">
        <AnimatedTabs
          tabs={TABS.map((t) => ({
            id: t.id,
            label: copy.activity.tabs[t.labelKey],
            count: counts[t.id],
          }))}
          value={tab}
          onChange={(next) => {
            setTab(next);
            setPage(0);
          }}
        />
        <SearchField
          placeholder={copy.activity.search}
          value={query}
          onChange={(v) => {
            setQuery(v);
            setPage(0);
          }}
          className="max-w-xs"
        />
      </div>

      <DataSection
        index={1}
        state={state}
        items={rows}
        skeletonRows={5}
        empty={empty}
        onRetry={retry}
      >
        {(items) => (
          <>
            <ul className="divide-y divide-stroke-subtle">
              {items.map((item) => {
                const Icon = KIND_ICON[item.kind];
                return (
                  <li key={`${item.kind}-${item.id}`}>
                    <InteractiveRow
                      onClick={() => setSelected(selectionFor(item))}
                      className="flex items-start gap-sp-6"
                    >
                      {/* Was a hand-rolled 9x9 plate, repeated verbatim on
                          three screens with three slightly different borders.
                          One primitive now, so the whole portal's icons
                          brighten with their row on hover. */}
                      <IconFrame icon={Icon} className="mt-sp-1" />
                      <span className="min-w-0 flex-1">
                        <span className="t-body-strong block truncate text-ink-1">
                          {item.title}
                        </span>
                        <span className="t-caption mt-sp-2 line-clamp-2 block text-ink-4">
                          {item.caption}
                        </span>
                        {item.kind === "conversation" && item.conversation ? (
                          <span className="mt-sp-4 block">
                            <TurnDensity
                              turns={turnCount(item.conversation.turns)}
                              max={maxTurns}
                            />
                          </span>
                        ) : null}
                      </span>
                      <span className="t-mono-s shrink-0 pt-sp-2 text-ink-5">
                        {relative(item.at)}
                      </span>
                      <span className="pt-sp-2">
                        <RowChevron />
                      </span>
                    </InteractiveRow>
                  </li>
                );
              })}
            </ul>
            <Pagination
              total={paginationTotal}
              limit={PAGE_SIZE}
              offset={page * PAGE_SIZE}
              onOffsetChange={(next) => setPage(Math.floor(next / PAGE_SIZE))}
              busy={state.isFetching}
            />
          </>
        )}
      </DataSection>

      <div className="space-y-sp-6">
        <AnimatedTabs
          groupId="activity-secondary"
          tabs={[
            { id: "calls", label: copy.activity.tabs.secondary.calls },
            { id: "messages", label: copy.activity.tabs.secondary.messages },
          ]}
          value={secondaryTab}
          onChange={setSecondaryTab}
        />
        {secondaryTab === "calls" ? (
          <DataSection
            state={callbacksQuery}
            items={callbacksQuery.data?.items ?? []}
            skeletonRows={4}
            empty={copy.empty.callbacks}
            onRetry={() => void callbacksQuery.refetch()}
          >
            {(items) => (
              <ul className="divide-y divide-stroke-subtle">
                {items.map((cb, i) => {
                  // CallbackItem.status is a plain string on the wire; both maps
                  // below are keyed by the three values the worker writes and both
                  // fall back, so an unexpected value degrades to a muted chip
                  // showing itself rather than to an empty cell.
                  const status = cb.status as keyof typeof copy.labels.callbackStatus;
                  return (
                    <li
                      key={cb.scheduled_time ?? `${cb.reason ?? "callback"}-${i}`}
                      className="group flex items-center gap-sp-5 py-sp-5"
                    >
                      <IconFrame icon={PhoneCall} />
                      <div className="min-w-0 flex-1">
                        <p className="t-body-strong truncate text-ink-1">
                          {cb.reason ?? copy.activity.tabs.callbacks}
                        </p>
                        <p className="t-mono-s mt-sp-1 text-ink-5">{dateTime(cb.scheduled_time)}</p>
                      </div>
                      {/* The status was the headline and the reason was the
                          caption, which put "Scheduled" in bold on every row
                          and buried the one line that says what the call is
                          about. Swapped: the reason leads, the status becomes
                          a chip like every other status in the portal. */}
                      <StatusChip
                        tone={CALLBACK_TONE[status] ?? "muted"}
                        live={status === "pending"}
                      >
                        {copy.labels.callbackStatus[status] ?? cb.status}
                      </StatusChip>
                    </li>
                  );
                })}
              </ul>
            )}
          </DataSection>
        ) : (
          <DataSection
            state={notificationsQuery}
            items={notificationsQuery.data?.items ?? []}
            skeletonRows={4}
            empty={copy.empty.notifications}
            onRetry={() => void notificationsQuery.refetch()}
          >
            {(items) => (
              <>
                <ul className="divide-y divide-stroke-subtle">
                  {items.map((n, i) => (
                    <li
                      key={`${n.created_at ?? "na"}-${i}`}
                      className="group flex items-center gap-sp-5 py-sp-5"
                    >
                      <IconFrame icon={CHANNEL_ICON[n.channel] ?? Bell} />
                      <div className="min-w-0 flex-1">
                        {/* The message leads and the channel drops to the
                            caption. A column of "Text message" in bold said
                            nothing; the template line is the message. */}
                        <p className="t-body-strong truncate text-ink-1">
                          {n.template_code
                            ? (copy.notificationTemplates[
                                n.template_code as keyof typeof copy.notificationTemplates
                              ] ?? copy.notifications.genericMessage)
                            : copy.notifications.genericMessage}
                        </p>
                        <p className="t-caption mt-sp-1 truncate text-ink-5">
                          {copy.labels.notificationChannel[n.channel]} ·{" "}
                          {relative(n.sent_at ?? n.created_at)}
                        </p>
                      </div>
                      <StatusChip tone={NOTIFICATION_TONE[n.status]}>
                        {copy.labels.notificationStatus[n.status]}
                      </StatusChip>
                    </li>
                  ))}
                </ul>
                <Pagination
                  total={notificationsQuery.data?.total ?? 0}
                  limit={NOTIF_PAGE_SIZE}
                  offset={notifPage * NOTIF_PAGE_SIZE}
                  onOffsetChange={(next) => setNotifPage(Math.floor(next / NOTIF_PAGE_SIZE))}
                  busy={notificationsQuery.isFetching}
                />
              </>
            )}
          </DataSection>
        )}
      </div>

      <Panel open={selected !== null} onClose={() => setSelected(null)} title={panelTitle}>
        {selected?.kind === "conversation" ? (
          <ConversationBody sessionId={selected.sessionId} />
        ) : selected?.kind === "request" ? (
          <RequestBody item={selected.item} />
        ) : selected ? (
          <CallbackBody item={selected.item} />
        ) : null}
      </Panel>
    </div>
  );
}
