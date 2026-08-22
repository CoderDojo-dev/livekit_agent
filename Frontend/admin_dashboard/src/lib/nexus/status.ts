import type { TranslationKey } from "@/lib/nexus/i18n";

// Chapter 1.7 â€” the canonical status truth table. No status exists outside it.
export type StatusShape = "disc" | "ring" | "half" | "triangle" | "square" | "bar";
export type StatusLevel = "critical" | "high" | "medium" | "low" | "inert";
export type StatusContainer = "flat" | "soft" | "outline" | "inverted";

export type StatusDefinition = {
  shape: StatusShape;
  level: StatusLevel;
  container: StatusContainer;
  /**
   * Translation key, not a word.
   *
   * This table used to carry the English label itself, and it is read by every status chip in the
   * console — so a French operator saw a French sidebar above a screen full of "Suspended",
   * "Overdue" and "Degraded". The shape and the level stay here because they are the design
   * system's decisions; only the word belongs to a language.
   */
  labelKey: TranslationKey;
};

export const STATUS: Record<string, StatusDefinition> = {
  active: { shape: "disc", level: "high", container: "soft", labelKey: "status.active" },
  inactive: {
    shape: "bar",
    level: "inert",
    container: "flat",
    labelKey: "status.inactive",
  },
  invited: {
    shape: "ring",
    level: "medium",
    container: "outline",
    labelKey: "status.invited",
  },
  suspended: {
    shape: "bar",
    level: "critical",
    container: "outline",
    labelKey: "status.suspended",
  },
  pending: {
    shape: "ring",
    level: "medium",
    container: "outline",
    labelKey: "status.pending",
  },
  open: { shape: "ring", level: "high", container: "outline", labelKey: "status.open" },
  in_progress: {
    shape: "half",
    level: "medium",
    container: "soft",
    labelKey: "status.in_progress",
  },
  resolved: {
    shape: "disc",
    level: "low",
    container: "soft",
    labelKey: "status.resolved",
  },
  closed: {
    shape: "square",
    level: "inert",
    container: "flat",
    labelKey: "status.closed",
  },
  escalated: {
    shape: "triangle",
    level: "critical",
    container: "inverted",
    labelKey: "status.escalated",
  },
  indexed: {
    shape: "disc",
    level: "high",
    container: "soft",
    labelKey: "status.indexed",
  },
  processing: {
    shape: "half",
    level: "medium",
    container: "soft",
    labelKey: "status.processing",
  },
  failed: {
    shape: "triangle",
    level: "critical",
    container: "outline",
    labelKey: "status.failed",
  },
  queued: {
    shape: "ring",
    level: "medium",
    container: "outline",
    labelKey: "status.queued",
  },
  paid: { shape: "disc", level: "high", container: "soft", labelKey: "status.paid" },
  overdue: {
    shape: "triangle",
    level: "critical",
    container: "inverted",
    labelKey: "status.overdue",
  },
  refunded: {
    shape: "square",
    level: "low",
    container: "flat",
    labelKey: "status.refunded",
  },
  online: { shape: "disc", level: "high", container: "soft", labelKey: "status.online" },
  away: { shape: "ring", level: "medium", container: "outline", labelKey: "status.away" },
  offline: {
    shape: "bar",
    level: "inert",
    container: "flat",
    labelKey: "status.offline",
  },
  on_call: {
    shape: "half",
    level: "high",
    container: "soft",
    labelKey: "status.on_call",
  },
  draft: { shape: "ring", level: "low", container: "outline", labelKey: "status.draft" },
  published: {
    shape: "disc",
    level: "high",
    container: "soft",
    labelKey: "status.published",
  },
  archived: {
    shape: "square",
    level: "inert",
    container: "flat",
    labelKey: "status.archived",
  },
  enabled: {
    shape: "disc",
    level: "high",
    container: "soft",
    labelKey: "status.enabled",
  },
  disabled: {
    shape: "bar",
    level: "inert",
    container: "flat",
    labelKey: "status.disabled",
  },
  reachable: { shape: "disc", level: "high", container: "soft", labelKey: "status.reachable" },
  degraded: { shape: "half", level: "medium", container: "outline", labelKey: "status.degraded" },
  unavailable: {
    shape: "triangle",
    level: "critical",
    container: "inverted",
    labelKey: "status.unavailable",
  },
  unknown: { shape: "ring", level: "inert", container: "flat", labelKey: "status.unknown" },
};

export type StatusKey = keyof typeof STATUS;
