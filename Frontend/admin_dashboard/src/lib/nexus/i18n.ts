/**
 * lib/nexus/i18n.ts — interface language for the console.
 *
 * SCOPE, stated honestly at the top because it matters more than the mechanism.
 *
 * This translates the SHELL: navigation, page titles and subtitles, and the vocabulary that
 * repeats on every screen (search, save, cancel, pagination, empty and error states). Page body
 * copy — the governance prose on /policies, the provenance notes, the KPI context lines — remains
 * English for now. Those strings are precise, legally-flavoured and frequently argued over; a
 * rough translation of "thresholds are enforced from POLICY_* environment variables" would be
 * worse than leaving it in the language it was written in.
 *
 * The mechanism below carries them the moment a translation exists: `t()` falls back to English
 * per key, so a partially filled dictionary renders a partially translated page rather than a
 * page full of missing-key markers.
 *
 * Arabic sets `dir="rtl"` on <html>. Layout uses CSS logical properties (start/end rather than
 * left/right) so the sidebar, paddings and alignment mirror without a second stylesheet.
 */

import { usePreferences } from "@/lib/nexus/preferences";

export const LOCALES = ["en", "fr", "ar"] as const;
export type Locale = (typeof LOCALES)[number];

export const LOCALE_LABEL: Record<Locale, string> = {
  en: "English",
  fr: "Français",
  ar: "العربية",
};

/** Short form for the topbar control. */
export const LOCALE_SHORT: Record<Locale, string> = {
  en: "EN",
  fr: "FR",
  ar: "ع",
};

export const RTL_LOCALES: readonly Locale[] = ["ar"];

export function isRtl(locale: Locale): boolean {
  return RTL_LOCALES.includes(locale);
}

/**
 * The English dictionary is the SOURCE OF TRUTH for the key set: its type defines what every
 * other locale may provide, so a typo in a translation is a compile error rather than a silent
 * fallback.
 */
const en = {
  /* ---- navigation sections ---- */
  "nav.section.PLATFORM": "Platform",
  "nav.section.KNOWLEDGE": "Knowledge",
  "nav.section.OPERATIONS": "Operations",
  "nav.section.INSIGHTS": "Insights",

  /* ---- navigation items ---- */
  "nav.overview": "Overview",
  "nav.customers": "Customers",
  "nav.escalations": "Escalations",
  "nav.tickets": "Tickets",
  "nav.disputes": "Claims",
  "nav.knowledge": "Knowledge Base",
  "nav.policies": "Policies",
  "nav.reference": "Reference",
  "nav.calls": "Calls & Transcripts",
  "nav.advisors": "Advisors",
  "nav.availability": "Availability",
  "nav.callbacks": "Callbacks",
  "nav.notifications": "Notifications",
  "nav.decisions": "Decisions",
  "nav.analytics": "Analytics",
  "nav.agents": "Agents",
  "nav.audit": "Audit",
  "nav.settings": "Settings",

  /* ---- page heads: the top bar's title and subtitle, on every screen ---- */
  "page.overview.subtitle": "Observed support KPIs, advisor availability and reported services.",
  "page.customers.subtitle": "Search CRM customer records and open customer details.",
  "page.escalations.subtitle": "Handoffs from the AI to a manager agent or a human advisor.",
  "page.tickets.subtitle": "Mirrored view of support tickets, read-only.",
  "page.disputes.subtitle": "Billing claims: the contested amount, the reason and the decision.",
  "page.knowledge.subtitle": "Sources the AI agent reads before it answers.",
  "page.policies.subtitle": "Governance thresholds enforced at runtime.",
  "page.reference.subtitle": "Admin-managed catalogs the agent reads at runtime.",
  "page.calls.subtitle": "End-of-call records across all customer sessions.",
  "page.advisors.subtitle": "Registry, availability and capacity.",
  "page.availability.subtitle": "Coverage across the rota.",
  "page.callbacks.subtitle": "Scheduled return calls awaiting an advisor.",
  "page.notifications.subtitle":
    "Written confirmations the platform attempted, and how they landed.",
  "page.decisions.subtitle": "Every policy verdict and the actions it authorized.",
  "page.analytics.subtitle": "Deep metrics across volume, quality and cost.",
  "page.agents.subtitle": "Review the agent catalog and observed activity.",
  "page.audit.subtitle": "Append-only ledger, integrity verification and retention operations.",
  "page.settings.subtitle": "Account and session security.",

  /* ---- /agents: trend chart + tool matrix ---- */
  "agents.trend.title": "Activity over time",
  "agents.trend.metricGroup": "Activity chart metric",
  "agents.trend.toggleSeries": "Show or hide series",
  "agents.tools.scopeGroup": "Tool list length",
  "agents.trend.subtitle":
    "Every persona on shared axes, so a spike can be traced to the one that absorbed it.",
  "agents.trend.metric.calls": "Calls",
  "agents.trend.metric.duration": "Duration",
  "agents.trend.metric.tokens": "Tokens",
  "agents.trend.axis.day": "Day",
  "agents.trend.unavailable": "Unavailable",
  "agents.trend.empty.title": "No activity in this window",
  "agents.trend.empty.body":
    "Nothing was observed over the selected days. Widen the window, or wait for the next call.",
  "agents.tools.title": "Tool calls by agent",
  "agents.tools.subtitle":
    "Which function tools each persona ran, how reliably, and how long they took.",
  "agents.tools.scope.top": "Top tools",
  "agents.tools.scope.all": "All",
  "agents.tools.total": "tool calls",
  "agents.tools.distinctTools": "distinct tools",
  "agents.tools.failureRate": "failed",
  "agents.tools.column.tool": "Tool",
  "agents.tools.column.calls": "Calls",
  "agents.tools.column.reliability": "Success",
  "agents.tools.column.latency": "Median",
  "agents.tools.empty.title": "No tool calls recorded",
  "agents.tools.empty.body":
    "Tool usage is recorded as calls happen and is not backfilled, so a window before collection began is empty.",
  "agents.tools.provenance":
    "Recorded by the worker when each tool finished, attributed to the persona that ran it. Latency is a median; a tool that reported no duration is excluded rather than counted as zero.",

  /* ---- status vocabulary (lib/nexus/status.ts, chapter 1.7) ---- */
  "status.active": "Active",
  "status.inactive": "Inactive",
  "status.invited": "Invited",
  "status.suspended": "Suspended",
  "status.pending": "Pending",
  "status.open": "Open",
  "status.in_progress": "In Progress",
  "status.resolved": "Resolved",
  "status.closed": "Closed",
  "status.escalated": "Escalated",
  "status.indexed": "Indexed",
  "status.processing": "Processing",
  "status.failed": "Failed",
  "status.queued": "Queued",
  "status.paid": "Paid",
  "status.overdue": "Overdue",
  "status.refunded": "Refunded",
  "status.online": "Online",
  "status.away": "Away",
  "status.offline": "Offline",
  "status.on_call": "On call",
  "status.draft": "Draft",
  "status.published": "Published",
  "status.archived": "Archived",
  "status.enabled": "Enabled",
  "status.disabled": "Disabled",
  "status.reachable": "Reachable",
  "status.degraded": "Degraded",
  "status.unavailable": "Unavailable",
  "status.unknown": "Unknown",

  /* ---- shell ---- */
  "shell.signOut": "Sign out",
  "shell.openNavigation": "Open navigation",
  "shell.theme.light": "Switch to light theme",
  "shell.theme.dark": "Switch to dark theme",
  "shell.language": "Language",
  "shell.primaryNavigation": "Primary",
  "shell.account": "Account",
  "shell.secure": "SECURE",

  /* ---- repeated vocabulary ---- */
  "common.search": "Search",
  "common.save": "Save changes",
  "common.cancel": "Cancel",
  "common.retry": "Try again",
  "common.loading": "Loading",
  "common.all": "All",
  "common.none": "None",

  /* ---- pagination ---- */
  "pager.previous": "Previous page",
  "pager.next": "Next page",
  "pager.page": "Page",
  "pager.showing": "Showing",
  "pager.of": "of",
  "pager.noRows": "No rows",

  /* ---- states ---- */
  "state.empty": "Nothing to show",
  "state.error": "Could not load",
  "state.forbidden": "Access denied",
  "state.expired": "Session expired",
} as const;

export type TranslationKey = keyof typeof en;
type Dictionary = Partial<Record<TranslationKey, string>>;

const fr: Dictionary = {
  "nav.section.PLATFORM": "Plateforme",
  "nav.section.KNOWLEDGE": "Connaissances",
  "nav.section.OPERATIONS": "Opérations",
  "nav.section.INSIGHTS": "Analyses",

  "nav.overview": "Vue d'ensemble",
  "nav.customers": "Clients",
  "nav.escalations": "Escalades",
  "nav.tickets": "Tickets",
  "nav.disputes": "Réclamations",
  "nav.knowledge": "Base de connaissances",
  "nav.policies": "Politiques",
  "nav.reference": "Référentiel",
  "nav.calls": "Appels et transcriptions",
  "nav.advisors": "Conseillers",
  "nav.availability": "Disponibilité",
  "nav.callbacks": "Rappels",
  "nav.notifications": "Notifications",
  "nav.decisions": "Décisions",
  "nav.analytics": "Analytique",
  "nav.agents": "Agents",
  "nav.audit": "Audit",
  "nav.settings": "Paramètres",

  "page.overview.subtitle":
    "Indicateurs du support observ\u00e9s, disponibilit\u00e9 des conseillers et services signal\u00e9s.",
  "page.customers.subtitle":
    "Rechercher les fiches clients du CRM et ouvrir le d\u00e9tail d'un client.",
  "page.escalations.subtitle":
    "Passages de l'IA vers un agent superviseur ou un conseiller humain.",
  "page.tickets.subtitle": "Vue miroir des tickets de support, en lecture seule.",
  "page.disputes.subtitle": "Réclamations de facturation : montant contesté, motif et décision.",
  "page.knowledge.subtitle": "Les sources que l'agent IA consulte avant de r\u00e9pondre.",
  "page.policies.subtitle": "Seuils de gouvernance appliqu\u00e9s \u00e0 l'ex\u00e9cution.",
  "page.reference.subtitle":
    "Catalogues g\u00e9r\u00e9s par l'administration et lus par l'agent \u00e0 l'ex\u00e9cution.",
  "page.calls.subtitle": "Comptes rendus de fin d'appel, toutes sessions clients confondues.",
  "page.advisors.subtitle": "Registre, disponibilit\u00e9 et capacit\u00e9.",
  "page.availability.subtitle": "Couverture sur l'ensemble du planning.",
  "page.callbacks.subtitle": "Rappels programm\u00e9s en attente d'un conseiller.",
  "page.notifications.subtitle":
    "Confirmations \u00e9crites tent\u00e9es par la plateforme, et leur aboutissement.",
  "page.decisions.subtitle": "Chaque verdict de politique et les actions qu'il a autoris\u00e9es.",
  "page.analytics.subtitle":
    "M\u00e9triques d\u00e9taill\u00e9es sur le volume, la qualit\u00e9 et le co\u00fbt.",
  "page.agents.subtitle": "Consulter le catalogue des agents et l'activit\u00e9 observ\u00e9e.",
  "page.audit.subtitle":
    "Journal en ajout seul, v\u00e9rification d'int\u00e9grit\u00e9 et op\u00e9rations de r\u00e9tention.",
  "page.settings.subtitle": "S\u00e9curit\u00e9 du compte et des sessions.",

  "agents.trend.title": "Activit\u00e9 dans le temps",
  "agents.trend.metricGroup": "M\u00e9trique du graphique d'activit\u00e9",
  "agents.trend.toggleSeries": "Afficher ou masquer la s\u00e9rie",
  "agents.tools.scopeGroup": "Longueur de la liste d'outils",
  "agents.trend.subtitle":
    "Chaque persona sur les m\u00eames axes, pour rattacher un pic \u00e0 celui qui l'a absorb\u00e9.",
  "agents.trend.metric.calls": "Appels",
  "agents.trend.metric.duration": "Dur\u00e9e",
  "agents.trend.metric.tokens": "Jetons",
  "agents.trend.axis.day": "Jour",
  "agents.trend.unavailable": "Indisponible",
  "agents.trend.empty.title": "Aucune activit\u00e9 sur cette p\u00e9riode",
  "agents.trend.empty.body":
    "Rien n'a \u00e9t\u00e9 observ\u00e9 sur les jours s\u00e9lectionn\u00e9s. \u00c9largissez la p\u00e9riode ou attendez le prochain appel.",
  "agents.tools.title": "Appels d'outils par agent",
  "agents.tools.subtitle":
    "Quels outils chaque persona a utilis\u00e9s, avec quelle fiabilit\u00e9 et en combien de temps.",
  "agents.tools.scope.top": "Principaux",
  "agents.tools.scope.all": "Tous",
  "agents.tools.total": "appels d'outils",
  "agents.tools.distinctTools": "outils distincts",
  "agents.tools.failureRate": "en \u00e9chec",
  "agents.tools.column.tool": "Outil",
  "agents.tools.column.calls": "Appels",
  "agents.tools.column.reliability": "R\u00e9ussite",
  "agents.tools.column.latency": "M\u00e9diane",
  "agents.tools.empty.title": "Aucun appel d'outil enregistr\u00e9",
  "agents.tools.empty.body":
    "L'usage des outils est enregistr\u00e9 au fil des appels et n'est pas r\u00e9troactif : une p\u00e9riode ant\u00e9rieure \u00e0 la collecte reste vide.",
  "agents.tools.provenance":
    "Enregistr\u00e9 par le worker \u00e0 la fin de chaque outil, attribu\u00e9 au persona qui l'a ex\u00e9cut\u00e9. La latence est une m\u00e9diane ; un outil sans dur\u00e9e rapport\u00e9e est exclu plut\u00f4t que compt\u00e9 comme z\u00e9ro.",

  "status.active": "Actif",
  "status.inactive": "Inactif",
  "status.invited": "Invité",
  "status.suspended": "Suspendu",
  "status.pending": "En attente",
  "status.open": "Ouvert",
  "status.in_progress": "En cours",
  "status.resolved": "Résolu",
  "status.closed": "Clôturé",
  "status.escalated": "Escaladé",
  "status.indexed": "Indexé",
  "status.processing": "Traitement",
  "status.failed": "Échec",
  "status.queued": "En file",
  "status.paid": "Payé",
  "status.overdue": "En retard",
  "status.refunded": "Remboursé",
  "status.online": "En ligne",
  "status.away": "Absent",
  "status.offline": "Hors ligne",
  "status.on_call": "En appel",
  "status.draft": "Brouillon",
  "status.published": "Publié",
  "status.archived": "Archivé",
  "status.enabled": "Activé",
  "status.disabled": "Désactivé",
  "status.reachable": "Joignable",
  "status.degraded": "Dégradé",
  "status.unavailable": "Indisponible",
  "status.unknown": "Inconnu",
  "shell.signOut": "Se déconnecter",
  "shell.openNavigation": "Ouvrir la navigation",
  "shell.theme.light": "Passer au thème clair",
  "shell.theme.dark": "Passer au thème sombre",
  "shell.language": "Langue",
  "shell.primaryNavigation": "Principale",

  "common.search": "Rechercher",
  "common.save": "Enregistrer",
  "common.cancel": "Annuler",
  "common.retry": "Réessayer",
  "common.loading": "Chargement",
  "common.all": "Tous",
  "common.none": "Aucun",

  "pager.previous": "Page précédente",
  "pager.next": "Page suivante",
  "pager.page": "Page",
  "pager.showing": "Affichage",
  "pager.of": "sur",
  "pager.noRows": "Aucune ligne",

  "state.empty": "Rien à afficher",
  "state.error": "Chargement impossible",
  "state.forbidden": "Accès refusé",
  "state.expired": "Session expirée",
};

const ar: Dictionary = {
  "nav.section.PLATFORM": "المنصة",
  "nav.section.KNOWLEDGE": "المعرفة",
  "nav.section.OPERATIONS": "العمليات",
  "nav.section.INSIGHTS": "التحليلات",

  "nav.overview": "نظرة عامة",
  "nav.customers": "العملاء",
  "nav.escalations": "التصعيدات",
  "nav.tickets": "التذاكر",
  "nav.disputes": "المطالبات",
  "nav.knowledge": "قاعدة المعرفة",
  "nav.policies": "السياسات",
  "nav.reference": "المراجع",
  "nav.calls": "المكالمات والنصوص",
  "nav.advisors": "المستشارون",
  "nav.availability": "التوفر",
  "nav.callbacks": "معاودة الاتصال",
  "nav.notifications": "الإشعارات",
  "nav.decisions": "القرارات",
  "nav.analytics": "التحليلات",
  "nav.agents": "الوكلاء",
  "nav.audit": "التدقيق",
  "nav.settings": "الإعدادات",

  "page.overview.subtitle":
    "\u0645\u0624\u0634\u0631\u0627\u062a \u0627\u0644\u062f\u0639\u0645 \u0627\u0644\u0645\u0631\u0635\u0648\u062f\u0629 \u0648\u062a\u0648\u0641\u0651\u0631 \u0627\u0644\u0645\u0633\u062a\u0634\u0627\u0631\u064a\u0646 \u0648\u0627\u0644\u062e\u062f\u0645\u0627\u062a \u0627\u0644\u0645\u0628\u0644\u0651\u063a \u0639\u0646\u0647\u0627.",
  "page.customers.subtitle":
    "\u0627\u0644\u0628\u062d\u062b \u0641\u064a \u0633\u062c\u0644\u0627\u062a \u0627\u0644\u0639\u0645\u0644\u0627\u0621 \u0648\u0641\u062a\u062d \u062a\u0641\u0627\u0635\u064a\u0644 \u0627\u0644\u0639\u0645\u064a\u0644.",
  "page.escalations.subtitle":
    "\u062a\u062d\u0648\u064a\u0644\u0627\u062a \u0645\u0646 \u0627\u0644\u0630\u0643\u0627\u0621 \u0627\u0644\u0627\u0635\u0637\u0646\u0627\u0639\u064a \u0625\u0644\u0649 \u0648\u0643\u064a\u0644 \u0645\u0634\u0631\u0641 \u0623\u0648 \u0645\u0633\u062a\u0634\u0627\u0631 \u0628\u0634\u0631\u064a.",
  "page.tickets.subtitle":
    "\u0639\u0631\u0636 \u0645\u0637\u0627\u0628\u0642 \u0644\u062a\u0630\u0627\u0643\u0631 \u0627\u0644\u062f\u0639\u0645\u060c \u0644\u0644\u0642\u0631\u0627\u0621\u0629 \u0641\u0642\u0637.",
  "page.disputes.subtitle": "مطالبات الفوترة: المبلغ المتنازع عليه والسبب والقرار.",
  "page.knowledge.subtitle":
    "\u0627\u0644\u0645\u0635\u0627\u062f\u0631 \u0627\u0644\u062a\u064a \u064a\u0642\u0631\u0623\u0647\u0627 \u0627\u0644\u0648\u0643\u064a\u0644 \u0642\u0628\u0644 \u0627\u0644\u0625\u062c\u0627\u0628\u0629.",
  "page.policies.subtitle":
    "\u062d\u062f\u0648\u062f \u0627\u0644\u062d\u0648\u0643\u0645\u0629 \u0627\u0644\u0645\u0637\u0628\u064e\u0651\u0642\u0629 \u0623\u062b\u0646\u0627\u0621 \u0627\u0644\u062a\u0634\u063a\u064a\u0644.",
  "page.reference.subtitle":
    "\u0627\u0644\u0643\u062a\u0627\u0644\u0648\u062c\u0627\u062a \u0627\u0644\u062a\u064a \u062a\u062f\u064a\u0631\u0647\u0627 \u0627\u0644\u0625\u062f\u0627\u0631\u0629 \u0648\u064a\u0642\u0631\u0623\u0647\u0627 \u0627\u0644\u0648\u0643\u064a\u0644 \u0623\u062b\u0646\u0627\u0621 \u0627\u0644\u062a\u0634\u063a\u064a\u0644.",
  "page.calls.subtitle":
    "\u0633\u062c\u0644\u0627\u062a \u0646\u0647\u0627\u064a\u0629 \u0627\u0644\u0645\u0643\u0627\u0644\u0645\u0629 \u0639\u0628\u0631 \u062c\u0645\u064a\u0639 \u062c\u0644\u0633\u0627\u062a \u0627\u0644\u0639\u0645\u0644\u0627\u0621.",
  "page.advisors.subtitle":
    "\u0627\u0644\u0633\u062c\u0644 \u0648\u0627\u0644\u062a\u0648\u0641\u0651\u0631 \u0648\u0627\u0644\u0637\u0627\u0642\u0629 \u0627\u0644\u0627\u0633\u062a\u064a\u0639\u0627\u0628\u064a\u0629.",
  "page.availability.subtitle":
    "\u0627\u0644\u062a\u063a\u0637\u064a\u0629 \u0639\u0644\u0649 \u0643\u0627\u0645\u0644 \u062c\u062f\u0648\u0644 \u0627\u0644\u0645\u0646\u0627\u0648\u0628\u0627\u062a.",
  "page.callbacks.subtitle":
    "\u0645\u0643\u0627\u0644\u0645\u0627\u062a \u0645\u0639\u0627\u0648\u062f\u0629 \u0645\u062c\u062f\u0648\u0644\u0629 \u0641\u064a \u0627\u0646\u062a\u0638\u0627\u0631 \u0645\u0633\u062a\u0634\u0627\u0631.",
  "page.notifications.subtitle":
    "\u0627\u0644\u062a\u0623\u0643\u064a\u062f\u0627\u062a \u0627\u0644\u0645\u0643\u062a\u0648\u0628\u0629 \u0627\u0644\u062a\u064a \u062d\u0627\u0648\u0644\u062a \u0627\u0644\u0645\u0646\u0635\u0629 \u0625\u0631\u0633\u0627\u0644\u0647\u0627\u060c \u0648\u0646\u062a\u064a\u062c\u062a\u0647\u0627.",
  "page.decisions.subtitle":
    "\u0643\u0644 \u062d\u0643\u0645 \u0633\u064a\u0627\u0633\u0629 \u0648\u0627\u0644\u0625\u062c\u0631\u0627\u0621\u0627\u062a \u0627\u0644\u062a\u064a \u0623\u0630\u0646 \u0628\u0647\u0627.",
  "page.analytics.subtitle":
    "\u0645\u0642\u0627\u064a\u064a\u0633 \u0645\u0641\u0635\u0651\u0644\u0629 \u0644\u0644\u062d\u062c\u0645 \u0648\u0627\u0644\u062c\u0648\u062f\u0629 \u0648\u0627\u0644\u062a\u0643\u0644\u0641\u0629.",
  "page.agents.subtitle":
    "\u0645\u0631\u0627\u062c\u0639\u0629 \u0643\u062a\u0627\u0644\u0648\u062c \u0627\u0644\u0648\u0643\u0644\u0627\u0621 \u0648\u0627\u0644\u0646\u0634\u0627\u0637 \u0627\u0644\u0645\u0631\u0635\u0648\u062f.",
  "page.audit.subtitle":
    "\u0633\u062c\u0644 \u0628\u0627\u0644\u0625\u0636\u0627\u0641\u0629 \u0641\u0642\u0637\u060c \u0648\u0627\u0644\u062a\u062d\u0642\u0642 \u0645\u0646 \u0627\u0644\u0633\u0644\u0627\u0645\u0629 \u0648\u0639\u0645\u0644\u064a\u0627\u062a \u0627\u0644\u0627\u062d\u062a\u0641\u0627\u0638.",
  "page.settings.subtitle":
    "\u0623\u0645\u0627\u0646 \u0627\u0644\u062d\u0633\u0627\u0628 \u0648\u0627\u0644\u062c\u0644\u0633\u0627\u062a.",

  "agents.trend.title":
    "\u0627\u0644\u0646\u0634\u0627\u0637 \u0639\u0628\u0631 \u0627\u0644\u0632\u0645\u0646",
  "agents.trend.metricGroup":
    "\u0645\u0642\u064a\u0627\u0633 \u0631\u0633\u0645 \u0627\u0644\u0646\u0634\u0627\u0637",
  "agents.trend.toggleSeries":
    "\u0625\u0638\u0647\u0627\u0631 \u0627\u0644\u0633\u0644\u0633\u0644\u0629 \u0623\u0648 \u0625\u062e\u0641\u0627\u0624\u0647\u0627",
  "agents.tools.scopeGroup":
    "\u0637\u0648\u0644 \u0642\u0627\u0626\u0645\u0629 \u0627\u0644\u0623\u062f\u0648\u0627\u062a",
  "agents.trend.subtitle":
    "\u0643\u0644 \u0648\u0643\u064a\u0644 \u0639\u0644\u0649 \u0627\u0644\u0645\u062d\u0627\u0648\u0631 \u0646\u0641\u0633\u0647\u0627\u060c \u0644\u0631\u0628\u0637 \u0623\u064a \u0627\u0631\u062a\u0641\u0627\u0639 \u0628\u0645\u0646 \u0627\u0633\u062a\u0648\u0639\u0628\u0647.",
  "agents.trend.metric.calls": "\u0627\u0644\u0645\u0643\u0627\u0644\u0645\u0627\u062a",
  "agents.trend.metric.duration": "\u0627\u0644\u0645\u062f\u0629",
  "agents.trend.metric.tokens": "\u0627\u0644\u0631\u0645\u0648\u0632",
  "agents.trend.axis.day": "\u0627\u0644\u064a\u0648\u0645",
  "agents.trend.unavailable": "\u063a\u064a\u0631 \u0645\u062a\u0627\u062d",
  "agents.trend.empty.title":
    "\u0644\u0627 \u064a\u0648\u062c\u062f \u0646\u0634\u0627\u0637 \u0641\u064a \u0647\u0630\u0647 \u0627\u0644\u0641\u062a\u0631\u0629",
  "agents.trend.empty.body":
    "\u0644\u0645 \u064a\u064f\u0631\u0635\u062f \u0634\u064a\u0621 \u062e\u0644\u0627\u0644 \u0627\u0644\u0623\u064a\u0627\u0645 \u0627\u0644\u0645\u062d\u062f\u062f\u0629. \u0648\u0633\u0651\u0639 \u0627\u0644\u0641\u062a\u0631\u0629 \u0623\u0648 \u0627\u0646\u062a\u0638\u0631 \u0627\u0644\u0645\u0643\u0627\u0644\u0645\u0629 \u0627\u0644\u062a\u0627\u0644\u064a\u0629.",
  "agents.tools.title":
    "\u0627\u0633\u062a\u062f\u0639\u0627\u0621\u0627\u062a \u0627\u0644\u0623\u062f\u0648\u0627\u062a \u062d\u0633\u0628 \u0627\u0644\u0648\u0643\u064a\u0644",
  "agents.tools.subtitle":
    "\u0627\u0644\u0623\u062f\u0648\u0627\u062a \u0627\u0644\u062a\u064a \u0627\u0633\u062a\u062e\u062f\u0645\u0647\u0627 \u0643\u0644 \u0648\u0643\u064a\u0644\u060c \u0648\u0645\u062f\u0649 \u0645\u0648\u062b\u0648\u0642\u064a\u062a\u0647\u0627 \u0648\u0632\u0645\u0646\u0647\u0627.",
  "agents.tools.scope.top": "\u0627\u0644\u0623\u0628\u0631\u0632",
  "agents.tools.scope.all": "\u0627\u0644\u0643\u0644",
  "agents.tools.total": "\u0627\u0633\u062a\u062f\u0639\u0627\u0621 \u0623\u062f\u0627\u0629",
  "agents.tools.distinctTools":
    "\u0623\u062f\u0648\u0627\u062a \u0645\u062e\u062a\u0644\u0641\u0629",
  "agents.tools.failureRate": "\u0641\u0634\u0644\u062a",
  "agents.tools.column.tool": "\u0627\u0644\u0623\u062f\u0627\u0629",
  "agents.tools.column.calls": "\u0627\u0644\u0627\u0633\u062a\u062f\u0639\u0627\u0621\u0627\u062a",
  "agents.tools.column.reliability": "\u0627\u0644\u0646\u062c\u0627\u062d",
  "agents.tools.column.latency": "\u0627\u0644\u0648\u0633\u064a\u0637",
  "agents.tools.empty.title":
    "\u0644\u0645 \u062a\u064f\u0633\u062c\u0644 \u0627\u0633\u062a\u062f\u0639\u0627\u0621\u0627\u062a",
  "agents.tools.empty.body":
    "\u064a\u064f\u0633\u062c\u0644 \u0627\u0633\u062a\u062e\u062f\u0627\u0645 \u0627\u0644\u0623\u062f\u0648\u0627\u062a \u0623\u062b\u0646\u0627\u0621 \u0627\u0644\u0645\u0643\u0627\u0644\u0645\u0627\u062a \u062f\u0648\u0646 \u0623\u062b\u0631 \u0631\u062c\u0639\u064a\u060c \u0644\u0630\u0644\u0643 \u062a\u0638\u0647\u0631 \u0627\u0644\u0641\u062a\u0631\u0627\u062a \u0627\u0644\u0633\u0627\u0628\u0642\u0629 \u0641\u0627\u0631\u063a\u0629.",
  "agents.tools.provenance":
    "\u064a\u064f\u0633\u062c\u0644\u0647\u0627 \u0627\u0644\u0639\u0627\u0645\u0644 \u0639\u0646\u062f \u0627\u0646\u062a\u0647\u0627\u0621 \u0643\u0644 \u0623\u062f\u0627\u0629\u060c \u0648\u062a\u064f\u0646\u0633\u0628 \u0625\u0644\u0649 \u0627\u0644\u0648\u0643\u064a\u0644 \u0627\u0644\u0630\u064a \u0646\u0641\u0651\u0630\u0647\u0627. \u0627\u0644\u0632\u0645\u0646 \u0648\u0633\u064a\u0637\u060c \u0648\u0627\u0644\u0623\u062f\u0627\u0629 \u0628\u0644\u0627 \u0645\u062f\u0629 \u0645\u064f\u0628\u0644\u0651\u063a\u0629 \u062a\u064f\u0633\u062a\u062b\u0646\u0649 \u0648\u0644\u0627 \u062a\u064f\u062d\u062a\u0633\u0628 \u0635\u0641\u0631\u064b\u0627.",

  "status.active": "نشط",
  "status.inactive": "غير نشط",
  "status.invited": "مدعو",
  "status.suspended": "موقوف",
  "status.pending": "قيد الانتظار",
  "status.open": "مفتوح",
  "status.in_progress": "قيد التنفيذ",
  "status.resolved": "تم الحل",
  "status.closed": "مغلق",
  "status.escalated": "مُصعَّد",
  "status.indexed": "مفهرس",
  "status.processing": "قيد المعالجة",
  "status.failed": "فشل",
  "status.queued": "في الطابور",
  "status.paid": "مدفوع",
  "status.overdue": "متأخر",
  "status.refunded": "مُسترد",
  "status.online": "متصل",
  "status.away": "غائب",
  "status.offline": "غير متصل",
  "status.on_call": "في مكالمة",
  "status.draft": "مسودة",
  "status.published": "منشور",
  "status.archived": "مؤرشف",
  "status.enabled": "مفعّل",
  "status.disabled": "معطّل",
  "status.reachable": "يمكن الوصول",
  "status.degraded": "متدهور",
  "status.unavailable": "غير متوفر",
  "status.unknown": "غير معروف",
  "shell.signOut": "تسجيل الخروج",
  "shell.openNavigation": "فتح التنقل",
  "shell.theme.light": "التبديل إلى الوضع الفاتح",
  "shell.theme.dark": "التبديل إلى الوضع الداكن",
  "shell.language": "اللغة",
  "shell.primaryNavigation": "الرئيسية",
  "shell.account": "الحساب",
  "shell.secure": "آمن",

  "common.search": "بحث",
  "common.save": "حفظ التغييرات",
  "common.cancel": "إلغاء",
  "common.retry": "إعادة المحاولة",
  "common.loading": "جارٍ التحميل",
  "common.all": "الكل",
  "common.none": "لا شيء",

  "pager.previous": "الصفحة السابقة",
  "pager.next": "الصفحة التالية",
  "pager.page": "صفحة",
  "pager.showing": "عرض",
  "pager.of": "من",
  "pager.noRows": "لا توجد صفوف",

  "state.empty": "لا شيء لعرضه",
  "state.error": "تعذر التحميل",
  "state.forbidden": "تم رفض الوصول",
  "state.expired": "انتهت الجلسة",
};

const DICTIONARIES: Record<Locale, Dictionary> = { en, fr, ar };

/**
 * Translate one key.
 *
 * Falls back to English PER KEY rather than per locale, so an incomplete translation degrades
 * one string at a time instead of dropping the whole page back to English — and never renders a
 * raw key at the user.
 */
export function translate(locale: Locale, key: TranslationKey): string {
  return DICTIONARIES[locale]?.[key] ?? en[key];
}

/** Reactive translator bound to the stored preference. */
export function useTranslation() {
  const { locale } = usePreferences();

  return {
    locale,
    rtl: isRtl(locale),
    t: (key: TranslationKey) => translate(locale, key),
  };
}
