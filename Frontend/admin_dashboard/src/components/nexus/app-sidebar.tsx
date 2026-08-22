import { Link, useRouterState } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import {
  NAV,
  NAV_SECTIONS,
  ACCOUNT_FALLBACK,
  canSeeNavItem,
  type AccountInfo,
} from "@/lib/nexus/nav";
import { Avatar, NavBadge, PresenceDot } from "@/components/nexus/primitives";
import { BrandMark } from "@/components/nexus/brand-mark";
import { CountSwap } from "@/components/nexus/motion";
import { Route as RootRoute } from "@/routes/__root";
import { ROLE_LABEL } from "@/lib/api/session";
import { initials as toInitials } from "@/lib/nexus/format";
import { BRAND } from "@/lib/nexus/brand";
import { getNavCounts } from "@/lib/api/nav-counts.server";
import { navKeys } from "@/lib/nexus/query-keys";
import { usePreferences } from "@/lib/nexus/preferences";
import { useTranslation, type TranslationKey } from "@/lib/nexus/i18n";
import { cn } from "@/lib/utils";

type SidebarContentProps = {
  className?: string;
  onNavigate?: () => void;
};

export function SidebarContent({ className, onNavigate }: SidebarContentProps) {
  const pathname = useRouterState({
    select: (state) => state.location.pathname,
  });
  const { session } = RootRoute.useRouteContext();
  const { showNavCounts } = usePreferences();
  const { t } = useTranslation();

  /**
   * Live queue counts. One request for all three badges (see nav-counts.server.ts).
   *
   * `staleTime` keeps navigation between pages from refetching; `refetchInterval` keeps a rail
   * that stays mounted for hours from going quietly stale. Both are conservative on purpose —
   * a badge is ambient information, not a live ticker, and it must never compete for bandwidth
   * with the page the user is actually reading.
   */
  const counts = useQuery({
    queryKey: navKeys.counts(),
    queryFn: () => getNavCounts(),
    /* Disabled outright when the badges are switched off in Settings: the poll exists only to
     * feed them, so leaving it running would be a request nobody reads. */
    enabled: session !== null && showNavCounts,
    staleTime: 30_000,
    refetchInterval: 60_000,
    refetchIntervalInBackground: false,
    // A failed badge fetch must never surface an error state in the navigation rail.
    retry: 1,
  });

  const account: AccountInfo = session
    ? {
        name: session.sub.split("@")[0] ?? session.sub,
        role: ROLE_LABEL[session.role],
        email: session.sub,
        initials: toInitials((session.sub.split("@")[0] ?? "").replace(/[._-]/g, " ")) || "··",
      }
    : ACCOUNT_FALLBACK;

  return (
    <aside className={cn("h-full flex-col border-e border-stroke-subtle bg-surface-1", className)}>
      {/* h-16, matching the top bar beside it and the portal's rail header. At 60px the brand
          block sat a few pixels proud of the bar it is supposed to line up with. */}
      <div className="flex h-16 shrink-0 items-center gap-sp-5 border-b border-stroke-subtle px-sp-6">
        <BrandMark />
        {/* Name over version, stacked — the portal's arrangement. The version used to be pushed to
            the far edge by ml-auto, which left a 100px hole in the middle of the block. */}
        <div className="min-w-0">
          <div className="t-title-3 truncate text-ink-1">{BRAND.shortName}</div>
          <div className="t-micro-2 truncate text-ink-5">{BRAND.version}</div>
        </div>
      </div>

      <nav
        aria-label={t("shell.primaryNavigation")}
        className="flex-1 overflow-y-auto px-sp-4 py-sp-7"
      >
        {NAV_SECTIONS.map((section) => {
          const items = NAV.filter(
            (item) => item.section === section && canSeeNavItem(item, session),
          );

          if (items.length === 0) return null;

          return (
            <div key={section} className="mb-sp-8 last:mb-0">
              <p className="t-micro-2 px-sp-4 pb-sp-4 text-ink-5">
                {t(`nav.section.${section}` as TranslationKey)}
              </p>

              <div className="space-y-sp-1">
                {items.map((item) => {
                  const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
                  const Icon = item.icon;

                  /* null (not permitted, or the upstream did not answer) renders NO badge.
                   * Zero renders one: "0 open escalations" is a useful, earned fact, whereas a
                   * badge we could not compute must not be shown as if it were zero. */
                  const count =
                    showNavCounts && item.countKey ? (counts.data?.[item.countKey] ?? null) : null;

                  return (
                    <Link
                      key={item.id}
                      to={item.href as "/overview"}
                      onClick={onNavigate}
                      aria-current={active ? "page" : undefined}
                      className={cn(
                        "group relative flex h-9 items-center gap-sp-5 rounded-r-2 px-sp-4",
                        "t-ui transition-colors duration-200",
                        active
                          ? "bg-surface-3 text-ink-1"
                          : "text-ink-4 hover:bg-surface-2 hover:text-ink-2",
                      )}
                    >
                      {/* The active mark, inline rather than the `.nav-item::before` rule in
                          styles.css. That rule hung the stroke at inset-inline-start:-12px — i.e.
                          OUTSIDE the row, in the rail's padding — so it drew against the rail
                          edge instead of against the item. The portal draws it on the row's own
                          leading edge and animates its height, which is what makes the state
                          arrive rather than blink. */}
                      <span
                        aria-hidden="true"
                        className={cn(
                          "absolute start-0 top-1/2 w-0.5 -translate-y-1/2 rounded-r-1 bg-n-12 transition-[height,opacity] duration-200",
                          active ? "h-4 opacity-100" : "h-0 opacity-0",
                        )}
                      />
                      <Icon
                        className={cn(
                          "size-4 shrink-0 transition-colors duration-200",
                          active ? "text-ink-2" : "text-ink-5 group-hover:text-ink-3",
                        )}
                        aria-hidden="true"
                      />
                      <span className="min-w-0 truncate">
                        {t(`nav.${item.id}` as TranslationKey)}
                      </span>

                      {/* The portal's arrangement: the hint sits BEFORE the badge and only
                          fades, so it holds its width at rest and nothing on the row moves when
                          the cursor arrives. Previously the two shared one slot and swapped,
                          which shifted the row under the cursor. */}
                      <span className="ms-auto flex shrink-0 items-center gap-sp-4">
                        <span
                          aria-hidden="true"
                          className="nav-shortcut t-mono-s text-ink-5 opacity-0 transition-opacity duration-200 group-hover:opacity-100 group-focus-visible:opacity-100"
                        >
                          {item.shortcut}
                        </span>
                        {count !== null ? (
                          <NavBadge
                            count={count}
                            attention={item.countAttention === true && count > 0}
                          >
                            <CountSwap value={count > 999 ? "999+" : count} />
                          </NavBadge>
                        ) : null}
                      </span>
                    </Link>
                  );
                })}
              </div>
            </div>
          );
        })}
      </nav>

      {/* The account block, at the portal's footer padding. It stays here rather than being
          replaced by the portal's collapse control: this rail does not collapse, and the presence
          dot beside the avatar is the only place the console says "you are on shift". */}
      <div className="flex shrink-0 items-center gap-sp-4 border-t border-stroke-subtle p-sp-4">
        <div className="relative shrink-0">
          <Avatar initials={account.initials} size="sm" />
          <PresenceDot live className="absolute -bottom-px -right-px" />
        </div>

        <div className="min-w-0">
          <p className="truncate text-sm font-medium text-ink-1">{account.name}</p>
          <p className="t-caption truncate text-ink-5">{account.role}</p>
        </div>
      </div>
    </aside>
  );
}

export function AppSidebar() {
  return <SidebarContent className="fixed inset-y-0 start-0 z-20 hidden w-64 lg:flex" />;
}
