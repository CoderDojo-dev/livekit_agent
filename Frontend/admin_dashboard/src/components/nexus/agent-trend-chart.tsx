import { useMemo, useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Card, CardHeader, EmptyState, Segmented } from "@/components/nexus/primitives";
import { useTranslation } from "@/lib/nexus/i18n";
import { formatCompact, formatDuration, formatInteger } from "@/lib/nexus/format";
import type { AgentActivity } from "@/lib/api/agents.server";
import { dailyTokenTotal } from "@/lib/nexus/agent-view";
import { Activity } from "lucide-react";

/**
 * Every persona's activity on ONE set of axes.
 *
 * The table above this answers "what did each agent total?"; a shared-axis chart
 * answers the question a total cannot — whether two personas move together, and
 * which one absorbed a spike. Triage climbing while Billing stays flat is a
 * routing story, and it is invisible in five separate sparklines.
 *
 * WHY THE SERIES ARE NOT COLOUR-CODED
 * -----------------------------------
 * Chapter 4.6: status reads by shape, never by hue. Five categorical colours in a
 * monochrome console would be the only saturated thing on the page and would
 * still fail for a red-green colour-blind reader. The series separate by INK
 * LEVEL and by dash instead — the brightest line is the busiest agent, so the
 * ordering carries meaning rather than being an arbitrary palette lookup. Both
 * channels survive the light theme, because the ink scale inverts with it.
 *
 * A series can be muted by clicking its legend entry, which is the real answer to
 * a crowded chart: five lines is legible, and if it ever is not, the reader can
 * take some away.
 */

export type TrendMetric = "calls" | "duration" | "tokens";

/** Ink level + dash per series, brightest first. Beyond five it wraps, which is
 *  acceptable: the platform has five personas and the legend disambiguates. */
const SERIES_STYLE = [
  { stroke: "var(--ink-1)", dash: undefined },
  { stroke: "var(--ink-3)", dash: undefined },
  { stroke: "var(--ink-2)", dash: "5 4" },
  { stroke: "var(--ink-4)", dash: undefined },
  { stroke: "var(--ink-3)", dash: "2 4" },
] as const;

function seriesStyle(index: number) {
  return SERIES_STYLE[index % SERIES_STYLE.length]!;
}

/** "2026-08-14" -> "14 Thu", the axis format in the reference design. */
function axisDay(day: string, locale: string): string {
  const date = new Date(`${day}T00:00:00Z`);
  if (Number.isNaN(date.getTime())) return day;
  const weekday = new Intl.DateTimeFormat(locale, { weekday: "short", timeZone: "UTC" }).format(
    date,
  );
  return `${String(date.getUTCDate()).padStart(2, "0")} ${weekday}`;
}

function fullDay(day: string, locale: string): string {
  const date = new Date(`${day}T00:00:00Z`);
  if (Number.isNaN(date.getTime())) return day;
  return new Intl.DateTimeFormat(locale, {
    weekday: "long",
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  }).format(date);
}

function formatValue(value: number, metric: TrendMetric): string {
  if (metric === "duration") return formatDuration(value);
  if (metric === "tokens") return formatCompact(value);
  return formatInteger(value);
}

export function AgentTrendChart({ activity, locale }: { activity: AgentActivity; locale: string }) {
  const { t } = useTranslation();
  const [metric, setMetric] = useState<TrendMetric>("calls");
  const [muted, setMuted] = useState<ReadonlySet<string>>(new Set());

  const metricLabels: Record<TrendMetric, string> = {
    calls: t("agents.trend.metric.calls"),
    duration: t("agents.trend.metric.duration"),
    tokens: t("agents.trend.metric.tokens"),
  };

  /** Ordered by total, so the brightest ink lands on the busiest persona. */
  const personas = useMemo(
    () =>
      [...activity.personas]
        .sort((a, b) => b.attributed_calls - a.attributed_calls)
        .slice(0, SERIES_STYLE.length),
    [activity.personas],
  );

  const data = useMemo(() => {
    const days = personas[0]?.daily.map((point) => point.day) ?? [];
    return days.map((day) => {
      const row: Record<string, string | number | null> = { day };
      for (const persona of personas) {
        const point = persona.daily.find((entry) => entry.day === day);
        if (!point) {
          row[persona.persona] = null;
          continue;
        }
        row[persona.persona] =
          metric === "calls"
            ? point.attributed_calls
            : metric === "duration"
              ? point.attributed_call_duration_seconds
              : // Tokens are forward-only with no backfill, so a day before
                // collection began is genuinely unknown. null breaks the line
                // rather than drawing a floor of zeros that never happened.
                dailyTokenTotal(point);
      }
      return row;
    });
  }, [personas, metric]);

  const hasAnyValue = data.some((row) =>
    personas.some((persona) => typeof row[persona.persona] === "number"),
  );

  const toggle = (persona: string) =>
    setMuted((previous) => {
      const next = new Set(previous);
      if (next.has(persona)) next.delete(persona);
      // Never mute the last visible series: an empty chart is not a view state
      // anybody chose, it just looks broken.
      else if (previous.size < personas.length - 1) next.add(persona);
      return next;
    });

  return (
    <Card>
      <CardHeader
        title={t("agents.trend.title")}
        subtitle={t("agents.trend.subtitle")}
        icon={Activity}
        action={
          // Labelled group: the page also carries a metric switcher for the
          // table's sparkline column, so two controls read "Tokens". Without a
          // group name a screen-reader user hears the same button twice and
          // cannot tell which view either one drives.
          <div role="group" aria-label={t("agents.trend.metricGroup")}>
            <Segmented
              groupId="agent-trend-metric"
              items={[metricLabels.calls, metricLabels.duration, metricLabels.tokens]}
              active={metricLabels[metric]}
              onSelect={(value) => {
                const next = (Object.keys(metricLabels) as TrendMetric[]).find(
                  (key) => metricLabels[key] === value,
                );
                if (next) setMetric(next);
              }}
            />
          </div>
        }
      />

      {!hasAnyValue ? (
        <div className="mt-sp-6">
          <EmptyState
            icon={Activity}
            title={t("agents.trend.empty.title")}
            description={t("agents.trend.empty.body")}
          />
        </div>
      ) : (
        <>
          {/* Legend above the plot, as in the reference: a dot, a name, and a
           *  running total so the chart is readable without hovering. */}
          <div className="mt-sp-6 flex flex-wrap items-center gap-x-sp-7 gap-y-sp-3">
            {personas.map((persona, index) => {
              const style = seriesStyle(index);
              const isMuted = muted.has(persona.persona);
              const total = data.reduce((sum, row) => {
                const value = row[persona.persona];
                return sum + (typeof value === "number" ? value : 0);
              }, 0);
              return (
                <button
                  key={persona.persona}
                  type="button"
                  onClick={() => toggle(persona.persona)}
                  aria-pressed={!isMuted}
                  // Named for what it DOES, not just what it is. A bare persona
                  // name would tell a screen-reader user nothing about the
                  // button's effect, and it would be indistinguishable from the
                  // table row above that opens that persona's detail panel.
                  aria-label={`${t("agents.trend.toggleSeries")}: ${persona.persona}`}
                  className="focus-ring group flex items-center gap-sp-3 rounded-r-1 px-sp-2 py-sp-1 transition-opacity duration-200"
                  style={{ opacity: isMuted ? 0.35 : 1 }}
                >
                  <span
                    aria-hidden="true"
                    className="size-[7px] shrink-0 rounded-r-1"
                    style={{ background: style.stroke }}
                  />
                  <span className="t-label text-ink-2">{persona.persona}</span>
                  <span className="t-mono text-ink-4">{formatValue(total, metric)}</span>
                </button>
              );
            })}
          </div>

          <div role="img" aria-label={t("agents.trend.title")} className="mt-sp-6 h-[280px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data} margin={{ top: 8, right: 8, bottom: 4, left: -12 }}>
                {/* Horizontal rules only. Vertical ones add a second grid the eye
                 *  has to read past to compare two lines at the same x. */}
                <CartesianGrid vertical={false} stroke="var(--stroke-subtle)" strokeDasharray="0" />
                <XAxis
                  dataKey="day"
                  tickFormatter={(day: string) => axisDay(day, locale)}
                  tick={{ fill: "var(--ink-5)", fontSize: 11 }}
                  tickLine={false}
                  axisLine={false}
                  minTickGap={18}
                  interval="preserveStartEnd"
                />
                <YAxis
                  tick={{ fill: "var(--ink-5)", fontSize: 11 }}
                  tickLine={false}
                  axisLine={false}
                  width={56}
                  tickFormatter={(value: number) =>
                    metric === "duration" ? formatDuration(value) : formatCompact(value)
                  }
                />
                <Tooltip
                  cursor={{ stroke: "var(--stroke-strong)", strokeWidth: 1 }}
                  content={({ active, payload, label }) => {
                    if (!active || !payload?.length) return null;
                    return (
                      <div className="rounded-r-2 border border-stroke-default bg-surface-2 px-sp-5 py-sp-4 shadow-elev-2">
                        <div className="t-label mb-sp-3 text-ink-3">
                          {fullDay(String(label), locale)}
                        </div>
                        <div className="flex flex-col gap-sp-2">
                          {payload.map((entry) => (
                            <div key={String(entry.dataKey)} className="flex items-center gap-sp-4">
                              <span
                                aria-hidden="true"
                                className="size-[6px] shrink-0 rounded-r-1"
                                style={{ background: entry.color }}
                              />
                              <span className="t-caption flex-1 text-ink-2">
                                {String(entry.dataKey)}
                              </span>
                              <span className="t-mono text-ink-1">
                                {typeof entry.value === "number"
                                  ? formatValue(entry.value, metric)
                                  : t("agents.trend.unavailable")}
                              </span>
                            </div>
                          ))}
                        </div>
                      </div>
                    );
                  }}
                />
                {personas.map((persona, index) => {
                  if (muted.has(persona.persona)) return null;
                  const style = seriesStyle(index);
                  return (
                    <Line
                      key={persona.persona}
                      type="monotone"
                      dataKey={persona.persona}
                      stroke={style.stroke}
                      strokeWidth={1.75}
                      strokeDasharray={style.dash}
                      // A ring, not a filled disc: the surface shows through, so
                      // a point sitting on another line stays readable.
                      dot={{
                        r: 3,
                        fill: "var(--surface-1)",
                        stroke: style.stroke,
                        strokeWidth: 1.5,
                      }}
                      activeDot={{ r: 4.5, fill: "var(--surface-1)", strokeWidth: 2 }}
                      // Null means "not collected", not zero. Breaking the line
                      // is the honest rendering of a gap.
                      connectNulls={false}
                      isAnimationActive={false}
                    />
                  );
                })}
              </LineChart>
            </ResponsiveContainer>
          </div>

          {/* The chart is an image to a screen reader; this is the same data. */}
          <table className="sr-only">
            <caption>{t("agents.trend.title")}</caption>
            <thead>
              <tr>
                <th scope="col">{t("agents.trend.axis.day")}</th>
                {personas.map((persona) => (
                  <th scope="col" key={persona.persona}>
                    {persona.persona}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.map((row) => (
                <tr key={String(row["day"])}>
                  <th scope="row">{fullDay(String(row["day"]), locale)}</th>
                  {personas.map((persona) => {
                    const value = row[persona.persona];
                    return (
                      <td key={persona.persona}>
                        {typeof value === "number"
                          ? formatValue(value, metric)
                          : t("agents.trend.unavailable")}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </Card>
  );
}
