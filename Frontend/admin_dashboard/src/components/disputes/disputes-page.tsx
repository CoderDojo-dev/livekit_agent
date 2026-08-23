import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Scale } from "lucide-react";
import {
  Button,
  Card,
  CardHeader,
  EmptyState,
  SearchInput,
  Segmented,
  StatusChip,
  Token,
} from "@/components/nexus/primitives";
import { PageSection } from "@/components/nexus/app-topbar";
import { ErrorState, ListSkeleton } from "@/components/nexus/states";
import { Pager } from "@/components/nexus/pager";
import { PageSwap } from "@/components/nexus/motion";
import { clampPage, slicePage } from "@/lib/nexus/paginate";
import { useAdaptivePageSize, ROW_HEIGHT } from "@/hooks/use-adaptive-page-size";
import { errorMessage } from "@/lib/api/errors";
import {
  listDisputes,
  updateDispute,
  type Dispute,
  type DisputeScope,
  type DisputeStatus,
} from "@/lib/api/disputes.server";
import {
  allowedTransitions,
  disputeMatches,
  disputeStatusKey,
  isClosed,
  reasonLabel,
  requiresNote,
  slaRemaining,
  statusLabel,
} from "@/lib/nexus/dispute-view";
import { formatAmount } from "@/lib/nexus/customer-view";
import { formatInstant } from "@/lib/nexus/audit-view";
import { cn } from "@/lib/utils";

// Same convention as escalations: the key factory is exported from the page file.
// eslint-disable-next-line react-refresh/only-export-components
export const disputeKeys = {
  all: ["disputes"] as const,
  list: (scope: DisputeScope) => [...disputeKeys.all, scope] as const,
};

const SCOPE_OPTIONS: { id: DisputeScope; label: string }[] = [
  { id: "open", label: "Open" },
  { id: "closed", label: "Answered" },
  { id: "all", label: "All" },
];

/**
 * BILLING CLAIMS (UC-FAC-06 / UC-FAC-07).
 *
 * The customer half shipped first: the agent can open a claim and the portal shows it with its
 * reason, amount and deadline. Without this screen none of that could be ANSWERED — a claim would
 * land in a table nobody could work, which is worse than the GLPI ticket it replaced, because at
 * least a ticket had a queue.
 *
 * Ordered by DEADLINE, not by recency. The claim closest to breaching its SLA is the one an
 * operator needs at the top; "newest first" buries exactly the row that matters.
 */
export function DisputesPage() {
  const queryClient = useQueryClient();
  const [scope, setScope] = useState<DisputeScope>("open");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<string | null>(null);

  const pageSize = useAdaptivePageSize({
    rowHeight: ROW_HEIGHT.listItem,
    // Taller than escalations: this list carries a counts strip above the search box.
    chrome: 490,
    min: 5,
    max: 10,
    fallback: 6,
  });

  const query = useQuery({
    queryKey: disputeKeys.list(scope),
    queryFn: () => listDisputes({ data: { scope, search: "", limit: 50, offset: 0 } }),
    staleTime: 15_000,
  });

  const rows = useMemo(
    () => (query.data?.items ?? []).filter((dispute) => disputeMatches(dispute, q)),
    [query.data, q],
  );

  const safePage = clampPage(page, rows.length, pageSize);
  const visible = slicePage(rows, safePage, pageSize);

  useEffect(() => {
    setPage(1);
  }, [scope, q]);

  const current: Dispute | undefined =
    rows.find((dispute) => dispute.reference === selected) ?? visible[0];

  return (
    <PageSection className="grid gap-sp-6 xl:grid-cols-[380px_1fr]">
      {/* ---------- List ---------- */}
      <Card padded={false} className="overflow-hidden">
        <div className="flex items-center justify-between gap-sp-5 border-b border-stroke-subtle p-sp-6">
          <span className="t-micro text-ink-5">Claims</span>
          <Segmented
            items={SCOPE_OPTIONS.map((option) => option.label)}
            active={SCOPE_OPTIONS.find((option) => option.id === scope)?.label ?? "Open"}
            onSelect={(label) => {
              const next = SCOPE_OPTIONS.find((option) => option.label === label);
              if (next) setScope(next.id);
              setSelected(null);
            }}
          />
        </div>

        {/* The counts come from the whole table, not the loaded page — an operator needs to know
            three claims are overdue even when none of them is on screen. */}
        {query.data ? (
          <div className="flex items-center gap-sp-5 border-b border-stroke-subtle px-sp-6 py-sp-4">
            <span className="t-caption text-ink-4">{query.data.counts.open} open</span>
            <span className="t-caption text-ink-5">·</span>
            <span className="t-caption text-ink-4">{query.data.counts.closed} answered</span>
            {query.data.counts.overdue > 0 ? (
              <Token strong className="ms-auto">
                {query.data.counts.overdue} overdue
              </Token>
            ) : null}
          </div>
        ) : null}

        <div className="border-b border-stroke-subtle p-sp-6">
          <SearchInput
            placeholder="Search reference, customer, invoice or reason"
            value={q}
            onChange={setQ}
          />
        </div>

        {query.isPending ? (
          <ListSkeleton rows={pageSize} />
        ) : query.isError ? (
          <div className="p-sp-6">
            <ErrorState error={query.error} onRetry={() => void query.refetch()} />
          </div>
        ) : rows.length === 0 ? (
          <div className="p-sp-7">
            <EmptyState
              icon={Scale}
              title={scope === "open" ? "No open claims" : "No claims recorded"}
              description={
                scope === "open"
                  ? "Every billing claim has been answered."
                  : "No customer has contested a charge yet."
              }
            />
          </div>
        ) : (
          <>
            <PageSwap pageKey={safePage}>
              <ul>
                {visible.map((dispute) => {
                  const active = current?.reference === dispute.reference;
                  const sla = slaRemaining(dispute);
                  return (
                    <li key={dispute.reference}>
                      <button
                        type="button"
                        onClick={() => setSelected(dispute.reference)}
                        className={cn(
                          "flex w-full items-start gap-sp-5 border-b border-stroke-subtle px-sp-6 py-sp-5 text-left transition-colors duration-[120ms]",
                          active ? "bg-surface-3" : "hover:bg-surface-3/60",
                        )}
                      >
                        <span className="min-w-0 flex-1">
                          <span className="flex items-center gap-sp-3">
                            <span className="t-ui block truncate text-ink-1">
                              {dispute.customer_name ?? dispute.customer_id}
                            </span>
                            {dispute.is_overdue ? <Token strong>Overdue</Token> : null}
                          </span>
                          <span className="t-caption block truncate text-ink-4">
                            {reasonLabel(dispute.reason_code)} ·{" "}
                            {formatAmount(dispute.disputed_amount, dispute.currency_code)}
                          </span>
                          <span className="t-mono-s block truncate text-ink-5">
                            {dispute.reference}
                            {sla ? ` · ${sla}` : ""}
                          </span>
                        </span>
                        <StatusChip status={disputeStatusKey(dispute.status)} />
                      </button>
                    </li>
                  );
                })}
              </ul>
            </PageSwap>
            <div className="border-t border-stroke-subtle px-sp-6 py-sp-5">
              <Pager
                page={safePage}
                pageSize={pageSize}
                total={rows.length}
                onPageChange={setPage}
                noun="claims"
                busy={query.isFetching && !query.isPending}
              />
              <p className="t-caption mt-sp-3 text-ink-5">Closest deadline first</p>
            </div>
          </>
        )}
      </Card>

      {/* ---------- Detail ---------- */}
      <Card padded={false}>
        {!current ? (
          <div className="p-sp-7">
            <EmptyState
              icon={Scale}
              title="No claim selected"
              description="Choose a claim to read what the customer contested and answer it."
            />
          </div>
        ) : (
          <DisputeDetail
            dispute={current}
            onDone={() => {
              void queryClient.invalidateQueries({ queryKey: disputeKeys.all });
            }}
          />
        )}
      </Card>
    </PageSection>
  );
}

function DisputeDetail({ dispute, onDone }: { dispute: Dispute; onDone: () => void }) {
  const [status, setStatus] = useState<DisputeStatus | "">("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);

  // A different claim is a different decision: never carry a half-typed note across.
  useEffect(() => {
    setStatus("");
    setNote("");
    setError(null);
  }, [dispute.reference]);

  const transitions = allowedTransitions(dispute);
  const noteRequired = status !== "" && requiresNote(status);
  const canSubmit = status !== "" && (!noteRequired || note.trim().length > 0);

  const mutation = useMutation({
    mutationFn: () =>
      updateDispute({
        data: { reference: dispute.reference, status: status as DisputeStatus, note: note.trim() },
      }),
    onSuccess: () => {
      setStatus("");
      setNote("");
      setError(null);
      onDone();
    },
    onError: (cause) => setError(errorMessage(cause)),
  });

  const sla = slaRemaining(dispute);

  return (
    <>
      <CardHeader
        title={dispute.reference}
        subtitle={`${reasonLabel(dispute.reason_code)} · ${formatAmount(
          dispute.disputed_amount,
          dispute.currency_code,
        )}`}
        action={<StatusChip status={disputeStatusKey(dispute.status)} />}
      />

      <div className="grid gap-sp-6 border-b border-stroke-subtle p-sp-7 sm:grid-cols-2">
        <Field label="Customer" value={dispute.customer_name ?? dispute.customer_id} />
        <Field label="Invoice" value={dispute.invoice_number ?? "—"} />
        <Field
          label="Opened"
          value={dispute.created_at ? formatInstant(dispute.created_at) : "—"}
        />
        <Field
          label="Deadline"
          value={
            dispute.sla_due_at
              ? `${formatInstant(dispute.sla_due_at)}${sla ? ` (${sla})` : ""}`
              : "—"
          }
        />
        <Field label="Raised via" value={dispute.opened_via} />
        <Field label="Status" value={statusLabel(dispute.status)} />
      </div>

      {dispute.description ? (
        <div className="border-b border-stroke-subtle p-sp-7">
          <div className="t-label text-ink-4">In the customer's words</div>
          <p className="t-ui-regular mt-sp-3 whitespace-pre-wrap text-ink-2">
            {dispute.description}
          </p>
        </div>
      ) : null}

      {isClosed(dispute) ? (
        /* Answered claims are read-only. The backend refuses a second decision too; showing the
           form here would offer an action guaranteed to fail. */
        <div className="p-sp-7">
          <div className="t-label text-ink-4">Decision</div>
          <p className="t-ui-regular mt-sp-3 whitespace-pre-wrap text-ink-2">
            {dispute.resolution_note ?? "—"}
          </p>
          <p className="t-caption mt-sp-4 text-ink-5">
            {statusLabel(dispute.status)}
            {dispute.resolved_by ? ` by ${dispute.resolved_by}` : ""}
            {dispute.resolved_at ? ` · ${formatInstant(dispute.resolved_at)}` : ""}
          </p>
        </div>
      ) : (
        <div className="space-y-sp-6 p-sp-7">
          <div>
            <div className="t-label text-ink-4">Answer this claim</div>
            <div className="mt-sp-4 flex flex-wrap gap-sp-3">
              {transitions.map((option) => (
                <Button
                  key={option}
                  type="button"
                  variant={status === option ? "primary" : "secondary"}
                  size="sm"
                  onClick={() => setStatus(status === option ? "" : option)}
                >
                  {statusLabel(option)}
                </Button>
              ))}
            </div>
          </div>

          <label className="flex flex-col gap-sp-3">
            <span className="t-label text-ink-3">
              Resolution note{noteRequired ? "" : " (optional)"}
            </span>
            <textarea
              value={note}
              onChange={(event) => setNote(event.target.value.slice(0, 1000))}
              maxLength={1000}
              rows={4}
              className="t-ui-regular w-full rounded-r-3 border border-stroke-default bg-surface-3 px-sp-5 py-sp-4 text-ink-1 transition-colors duration-[120ms] placeholder:text-ink-4 hover:border-stroke-strong focus:border-stroke-ink"
              placeholder="What was decided, and why?"
            />
            <span className="t-caption text-ink-5">
              {noteRequired
                ? "A decision needs a reason: this is what the customer is told, and your own record of why."
                : "Optional while the claim is still being worked."}
            </span>
          </label>

          {error ? <p className="t-caption text-ink-2">{error}</p> : null}

          <div className="flex items-center gap-sp-4">
            <Button
              type="button"
              variant="primary"
              disabled={!canSubmit || mutation.isPending}
              onClick={() => mutation.mutate()}
            >
              {mutation.isPending ? "Saving…" : "Save"}
            </Button>
            <span className="t-caption text-ink-5">
              Closing a claim restores the contested invoice and notifies the customer.
            </span>
          </div>
        </div>
      )}
    </>
  );
}

function Field({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="t-label text-ink-4">{label}</div>
      <div className="t-ui mt-sp-2 break-words text-ink-2">{value}</div>
    </div>
  );
}
