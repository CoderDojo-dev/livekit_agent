// Source of truth for primary navigation and its visibility requirements.
import type { AdminSession, BackendRole } from "@/lib/api/session";
import type { TranslationKey } from "@/lib/nexus/i18n";
import { hasRank } from "@/lib/api/session";
import {
  LayoutDashboard,
  Users,
  LifeBuoy,
  Ticket,
  BookOpen,
  ScrollText,
  GitBranch,
  Phone,
  Headset,
  PhoneOutgoing,
  CalendarClock,
  Send,
  BarChart3,
  Scale,
  Settings,
  Bot,
  ShieldCheck,
  type LucideIcon,
} from "lucide-react";

export type NavSection = "PLATFORM" | "KNOWLEDGE" | "OPERATIONS" | "INSIGHTS";

/** Which sidebar badge, if any, an item carries. Mirrors the keys of NavCounts. */
export type NavCountKey = "escalations" | "callbacks" | "tickets";

export type NavItem = {
  id: string;
  label: string;
  href: string;
  icon: LucideIcon;
  section: NavSection;
  shortcut: string;
  minimumRole?: BackendRole;
  /**
   * Renders a count badge from getNavCounts(). Present only on the three queues where a number
   * changes what an operator does next; an inventory count next to "Customers" would be trivia.
   */
  countKey?: NavCountKey;
  /**
   * Inverts the badge (n-12 on n-0). Reserved for queues that are WAITING ON A HUMAN, so the
   * emphasis means "act", not merely "exists".
   */
  countAttention?: boolean;
};

export const NAV: readonly NavItem[] = [
  {
    id: "overview",
    label: "Overview",
    href: "/overview",
    icon: LayoutDashboard,
    section: "PLATFORM",
    shortcut: "G O",
  },
  {
    id: "customers",
    label: "Customers",
    href: "/customers",
    icon: Users,
    section: "PLATFORM",
    shortcut: "G C",
  },
  {
    id: "escalations",
    label: "Escalations",
    href: "/escalations",
    icon: LifeBuoy,
    section: "PLATFORM",
    shortcut: "G E",
    countKey: "escalations",
    countAttention: true,
  },
  {
    id: "tickets",
    label: "Tickets",
    href: "/tickets",
    icon: Ticket,
    section: "PLATFORM",
    shortcut: "G T",
    countKey: "tickets",
  },
  {
    id: "disputes",
    label: "Claims",
    href: "/disputes",
    icon: Scale,
    section: "PLATFORM",
    shortcut: "G B",
    minimumRole: "superviseur",
  },
  {
    id: "knowledge",
    label: "Knowledge Base",
    href: "/knowledge",
    icon: BookOpen,
    section: "KNOWLEDGE",
    shortcut: "G K",
  },
  {
    id: "policies",
    label: "Policies",
    href: "/policies",
    icon: ScrollText,
    section: "KNOWLEDGE",
    shortcut: "G P",
    minimumRole: "administrateur",
  },
  {
    id: "reference",
    label: "Reference",
    href: "/reference",
    icon: GitBranch,
    section: "KNOWLEDGE",
    shortcut: "G R",
    minimumRole: "administrateur",
  },
  {
    id: "calls",
    label: "Calls & Transcripts",
    href: "/calls",
    icon: Phone,
    section: "OPERATIONS",
    shortcut: "G L",
  },
  {
    id: "advisors",
    label: "Advisors",
    href: "/advisors",
    icon: Headset,
    section: "OPERATIONS",
    shortcut: "G A",
  },
  {
    id: "availability",
    label: "Availability",
    href: "/availability",
    icon: CalendarClock,
    section: "OPERATIONS",
    shortcut: "G D",
  },
  {
    id: "callbacks",
    label: "Callbacks",
    href: "/callbacks",
    icon: PhoneOutgoing,
    section: "OPERATIONS",
    shortcut: "G B",
    countKey: "callbacks",
    countAttention: true,
  },
  {
    id: "notifications",
    label: "Notifications",
    href: "/notifications",
    icon: Send,
    section: "OPERATIONS",
    shortcut: "G M",
  },
  {
    id: "decisions",
    label: "Decisions",
    href: "/decisions",
    icon: Scale,
    section: "INSIGHTS",
    shortcut: "G J",
  },
  {
    id: "analytics",
    label: "Analytics",
    href: "/analytics",
    icon: BarChart3,
    section: "INSIGHTS",
    shortcut: "G N",
  },
  {
    id: "agents",
    label: "Agents",
    href: "/agents",
    icon: Bot,
    section: "INSIGHTS",
    shortcut: "G G",
  },
  {
    id: "audit",
    label: "Audit",
    href: "/audit",
    icon: ShieldCheck,
    section: "INSIGHTS",
    shortcut: "G U",
    minimumRole: "administrateur",
  },
  {
    id: "settings",
    label: "Settings",
    href: "/settings",
    icon: Settings,
    section: "INSIGHTS",
    shortcut: "G S",
  },
];

export function canSeeNavItem(item: NavItem, session: Pick<AdminSession, "role"> | null): boolean {
  return item.minimumRole === undefined || (session !== null && hasRank(session, item.minimumRole));
}

export const NAV_SECTIONS: readonly NavSection[] = [
  "PLATFORM",
  "KNOWLEDGE",
  "OPERATIONS",
  "INSIGHTS",
];

// Chapter 12.3 — imposed page titles and subtitles.
/**
 * The route -> page-head map.
 *
 * Holds KEYS, not sentences. The top bar used to render these two lines straight out of an English
 * literal while the sidebar three inches to its left went through `t()` — so switching the console
 * to French renamed the navigation and left the heading of every single screen in English. That is
 * the most visible half of a half-translated product.
 *
 * The title reuses the `nav.*` key the sidebar already owns, so a destination cannot be called one
 * thing in the rail and another at the top of its own page.
 */
export const PAGE_META: Record<string, { titleKey: TranslationKey; subtitleKey: TranslationKey }> =
  {
    "/overview": { titleKey: "nav.overview", subtitleKey: "page.overview.subtitle" },
    "/customers": { titleKey: "nav.customers", subtitleKey: "page.customers.subtitle" },
    "/escalations": { titleKey: "nav.escalations", subtitleKey: "page.escalations.subtitle" },
    "/tickets": { titleKey: "nav.tickets", subtitleKey: "page.tickets.subtitle" },
    "/disputes": { titleKey: "nav.disputes", subtitleKey: "page.disputes.subtitle" },
    "/knowledge": { titleKey: "nav.knowledge", subtitleKey: "page.knowledge.subtitle" },
    "/policies": { titleKey: "nav.policies", subtitleKey: "page.policies.subtitle" },
    "/reference": { titleKey: "nav.reference", subtitleKey: "page.reference.subtitle" },
    "/calls": { titleKey: "nav.calls", subtitleKey: "page.calls.subtitle" },
    "/advisors": { titleKey: "nav.advisors", subtitleKey: "page.advisors.subtitle" },
    "/availability": { titleKey: "nav.availability", subtitleKey: "page.availability.subtitle" },
    "/callbacks": { titleKey: "nav.callbacks", subtitleKey: "page.callbacks.subtitle" },
    "/notifications": { titleKey: "nav.notifications", subtitleKey: "page.notifications.subtitle" },
    "/decisions": { titleKey: "nav.decisions", subtitleKey: "page.decisions.subtitle" },
    "/analytics": { titleKey: "nav.analytics", subtitleKey: "page.analytics.subtitle" },
    "/agents": { titleKey: "nav.agents", subtitleKey: "page.agents.subtitle" },
    "/audit": { titleKey: "nav.audit", subtitleKey: "page.audit.subtitle" },
    "/settings": { titleKey: "nav.settings", subtitleKey: "page.settings.subtitle" },
  };

// Account is now derived from the signed session (see src/lib/api/session.ts).
// The shape is preserved so consuming components did not need restructuring.
export type AccountInfo = {
  name: string;
  role: string;
  email: string;
  initials: string;
};

/** Rendered only before the session resolves, and on the login screen. */
export const ACCOUNT_FALLBACK: AccountInfo = {
  name: "—",
  role: "—",
  email: "",
  initials: "··",
};
