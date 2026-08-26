import { useMemo, useState } from "react";
import { Wrench } from "lucide-react";
import { Card, CardHeader, EmptyState, Segmented } from "@/components/nexus/primitives";
import { useTranslation } from "@/lib/nexus/i18n";
import { formatInteger, formatPercent } from "@/lib/nexus/format";
import type { AgentToolUsage } from "@/lib/api/agents.server";

/**
 * Which tool each persona reaches for — a matrix, not five pie charts.
 *
 * WHY A MATRIX
 * ------------
 * The interesting facts here are all COMPARISONS ACROSS a row: that ticketing is
 * called by every persona, that `top_up` belongs to Account Services alone, that
 * a tool one agent leans on is untouched by its neighbour. A chart per agent
 * hides exactly that, because the reader has to hold five pictures in their head
 * to make one comparison. A grid puts the comparison on a single line.
 *
 * TOOLS ARE THE ROWS, AGENTS THE COLUMNS. There are five personas and dozens of
 * tools; five narrow columns fit any screen, and a long list of tools scrolls
 * the way lists are expected to. The transpose would need horizontal scrolling
 * to read a single agent, which is the worst axis to hide.
 *
 * INTENSITY, NOT COLOUR
 * ---------------------
 * Cell weight is opacity on a single ink, per chapter 4.6 — a heat palette would
 * be the only chroma in the console and would still fail a colour-blind reader.
 * Scaled against the row maximum rather than the global one: the question a row
 * answers is "who uses this tool", and against a global max every row but the
 * busiest would be a line of near-invisible squares.
 *
 * FAILURES ARE NOT SHADED, THEY ARE MARKED. A darker square cannot say whether it
 * means "used a lot" or "broke a lot", so reliability gets its own column and any
 * tool that failed at all is flagged outright. A failure rate is the one number
 * here somebody might need to act on today, and it must not be encodable as
 * "slightly darker".
 */

const MAX_ROWS = { compact: 10, all: 200 } as const;

function cellOpacity(calls: number, rowMax: number): number {
  if (calls <= 0) return 0;
  // Square-rooted so a tool used twice is visibly present next to one used
  // twenty times. Linear scaling renders the long tail as blank.
  const ratio = Math.sqrt(calls / Math.max(1, rowMax));
  return 0.18 + ratio * 0.82;
}

function formatLatency(ms: number | null, unavailable: string): string {
  if (ms === null) return unavailable;
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(ms < 10_000 ? 1 : 0)} s`;
}

export function AgentToolMatrix({ usage }: { usage: AgentToolUsage }) {
  const { t } = useTranslation();
  const [scope, setScope] = useState<"compact" | "all">("compact");
  const [focused, setFocused] = useState<string | null>(null);

  const scopeLabels = { compact: t("agents.tools.scope.top"), all: t("agents.tools.scope.all") };

  /** Columns ordered by volume so the busiest persona reads first, matching the
   *  trend chart's ordering above it. */
  const agents = useMemo(() => usage.personas.map((persona) => persona.persona), [usage.personas]);

  /** calls[tool][agent] — built once from the per-persona tool lists. */
  const grid = useMemo(() => {
    const map = new Map<string, Map<string, { calls: number; failed: number }>>();
    for (const persona of usage.personas) {
      for (const tool of persona.tools) {
        if (!map.has(tool.tool)) map.set(tool.tool, new Map());
        map.get(tool.tool)!.set(persona.persona, { calls: tool.calls, failed: tool.failed });
      }
    }
    return map;
  }, [usage.personas]);

  const rows = useMemo(() => usage.tools.slice(0, MAX_ROWS[scope]), [usage.tools, scope]);

  if (!usage.tools.length) {
    return (
      <Card>
        <CardHeader
          title={t("agents.tools.title")}
          subtitle={t("agents.tools.subtitle")}
          icon={Wrench}
        />
        <div className="mt-sp-6">
          <EmptyState
            icon={Wrench}
            title={t("agents.tools.empty.title")}
            description={t("agents.tools.empty.body")}
          />
        </div>
      </Card>
    );
  }

  const failureRate = usage.totals.calls ? usage.totals.failed / usage.totals.calls : 0;

  return (
    <Card>
      <CardHeader
        title={t("agents.tools.title")}
        subtitle={t("agents.tools.subtitle")}
        icon={Wrench}
        action={
          <div role="group" aria-label={t("agents.tools.scopeGroup")}>
            <Segmented
              groupId="agent-tool-scope"
              items={[scopeLabels.compact, scopeLabels.all]}
              active={scopeLabels[scope]}
              onSelect={(value) => setScope(value === scopeLabels.all ? "all" : "compact")}
            />
          </div>
        }
      />

      {/* Headline numbers, so the card answers its own question before the grid
       *  is read at all. */}
      <div className="mt-sp-6 flex flex-wrap items-baseline gap-x-sp-8 gap-y-sp-3">
        <Figure label={t("agents.tools.total")} value={formatInteger(usage.totals.calls)} />
        <Figure
          label={t("agents.tools.distinctTools")}
          value={formatInteger(usage.totals.distinct_tools)}
        />
        <Figure
          label={t("agents.tools.failureRate")}
          value={formatPercent(failureRate, 1)}
          muted={usage.totals.failed === 0}
        />
      </div>

      <div className="mt-sp-6 overflow-x-auto">
        <table
          aria-label={t("agents.tools.title")}
          className="w-full min-w-[640px] border-collapse"
        >
          <thead>
            <tr className="border-b border-stroke-default">
              <th scope="col" className="t-micro py-sp-4 text-start font-normal text-ink-4">
                {t("agents.tools.column.tool")}
              </th>
              {agents.map((agent) => (
                <th
                  key={agent}
                  scope="col"
                  className="t-micro px-sp-2 py-sp-4 text-center font-normal text-ink-4"
                >
                  {/* The persona names are long and the columns narrow; the full
                   *  name stays available to a pointer and a screen reader. */}
                  <span title={agent}>{agent.replace(/Agent$/, "")}</span>
                </th>
              ))}
              <th scope="col" className="t-micro py-sp-4 text-end font-normal text-ink-4">
                {t("agents.tools.column.calls")}
              </th>
              <th scope="col" className="t-micro py-sp-4 text-end font-normal text-ink-4">
                {t("agents.tools.column.reliability")}
              </th>
              <th scope="col" className="t-micro py-sp-4 text-end font-normal text-ink-4">
                {t("agents.tools.column.latency")}
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((tool) => {
              const byAgent = grid.get(tool.tool);
              const rowMax = Math.max(1, ...agents.map((agent) => byAgent?.get(agent)?.calls ?? 0));
              const isFocused = focused === tool.tool;
              const rate = tool.calls ? (tool.calls - tool.failed) / tool.calls : 1;
              return (
                <tr
                  key={tool.tool}
                  onMouseEnter={() => setFocused(tool.tool)}
                  onMouseLeave={() => setFocused(null)}
                  className="border-b border-stroke-subtle last:border-0 transition-colors duration-150"
                  style={isFocused ? { background: "var(--surface-2)" } : undefined}
                >
                  <th scope="row" className="py-sp-3 pe-sp-5 text-start font-normal">
                    <span className="t-mono text-ink-2">{tool.tool}</span>
                  </th>
                  {agents.map((agent) => {
                    const cell = byAgent?.get(agent);
                    const calls = cell?.calls ?? 0;
                    return (
                      <td key={agent} className="px-sp-2 py-sp-3">
                        <div className="flex justify-center">
                          {calls > 0 ? (
                            <span
                              title={`${agent} · ${tool.tool} · ${formatInteger(calls)}`}
                              className="flex size-[22px] items-center justify-center rounded-r-1"
                              style={{
                                background: "var(--ink-1)",
                                opacity: cellOpacity(calls, rowMax),
                              }}
                            >
                              <span className="t-micro-2 text-ink-inverse">{calls}</span>
                            </span>
                          ) : (
                            // An explicit dash, not an empty cell: "never called"
                            // is a finding, and a blank reads as missing data.
                            <span className="t-micro-2 text-ink-5" aria-label="0">
                              —
                            </span>
                          )}
                        </div>
                      </td>
                    );
                  })}
                  <td className="py-sp-3 text-end">
                    <span className="t-mono text-ink-2">{formatInteger(tool.calls)}</span>
                  </td>
                  <td className="py-sp-3 text-end">
                    <div className="flex items-center justify-end gap-sp-3">
                      <span className="h-[3px] w-[46px] overflow-hidden rounded-r-1 bg-surface-4">
                        <span
                          className="block h-full rounded-r-1 bg-ink-2"
                          style={{ width: `${Math.round(rate * 100)}%` }}
                        />
                      </span>
                      <span className={tool.failed > 0 ? "t-mono text-ink-1" : "t-mono text-ink-4"}>
                        {formatPercent(rate, tool.failed > 0 ? 1 : 0)}
                      </span>
                    </div>
                  </td>
                  <td className="py-sp-3 text-end">
                    <span className="t-mono text-ink-3">
                      {formatLatency(tool.median_duration_ms, t("agents.trend.unavailable"))}
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <p className="t-caption mt-sp-5 text-ink-5">{t("agents.tools.provenance")}</p>
    </Card>
  );
}

function Figure({
  label,
  value,
  muted = false,
}: {
  label: string;
  value: string;
  muted?: boolean;
}) {
  return (
    <div className="flex items-baseline gap-sp-3">
      <span className={muted ? "t-title-3 text-ink-3" : "t-title-3 text-ink-1"}>{value}</span>
      <span className="t-caption text-ink-4">{label}</span>
    </div>
  );
}
