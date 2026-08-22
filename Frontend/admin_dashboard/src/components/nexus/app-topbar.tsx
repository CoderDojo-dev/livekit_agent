import { useEffect, useState, type ReactNode } from "react";
import { useRouter, useRouterState } from "@tanstack/react-router";
import { Lock, PanelLeft } from "lucide-react";
import { NAV } from "@/lib/nexus/nav";
import { PAGE_META, ACCOUNT_FALLBACK, type AccountInfo } from "@/lib/nexus/nav";
import { IconFrame, Token } from "@/components/nexus/primitives";
import { AccountMenu } from "@/components/nexus/account-menu";
import { SidebarContent } from "@/components/nexus/app-sidebar";
import { ThemeToggle } from "@/components/nexus/theme-toggle";
import { LanguageToggle } from "@/components/nexus/language-toggle";
import { useTranslation } from "@/lib/nexus/i18n";
import { RouteProgress } from "@/components/nexus/route-progress";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet";
import { Route as RootRoute } from "@/routes/__root";
import { ROLE_LABEL } from "@/lib/api/session";
import { logout } from "@/lib/api/auth.server";
import { initials as toInitials } from "@/lib/nexus/format";
import { setActiveAccount } from "@/lib/nexus/preferences";
import { BRAND } from "@/lib/nexus/brand";
import { cn } from "@/lib/utils";

/**
 * Route -> glyph, read from the SAME nav table the sidebar draws from.
 *
 * So the mark beside a page's title is provably the mark highlighted in the rail, and adding a
 * destination cannot leave the two disagreeing. The portal does exactly this.
 */
const NAV_ICON = new Map(NAV.map((item) => [item.href, item.icon]));

export function AppTopbar() {
  const pathname = useRouterState({
    select: (state) => state.location.pathname,
  });
  const meta = PAGE_META[pathname];
  const Icon = NAV_ICON.get(pathname);
  const [scrolled, setScrolled] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const router = useRouter();
  const { session } = RootRoute.useRouteContext();
  const { t } = useTranslation();

  /*
   * Bind the preference store to the signed-in operator. Same reasoning as the portal: an advisor
   * and a supervisor sharing a workstation must not inherit each other's language and density,
   * and this writes the pointer the pre-paint script reads on the next load.
   */
  const subject = session?.sub;
  useEffect(() => {
    setActiveAccount(subject ?? null);
  }, [subject]);

  const account: AccountInfo = session
    ? {
        name: session.sub.split("@")[0] ?? session.sub,
        role: ROLE_LABEL[session.role],
        email: session.sub,
        initials: toInitials((session.sub.split("@")[0] ?? "").replace(/[._-]/g, " ")) || "··",
      }
    : ACCOUNT_FALLBACK;

  async function onSignOut() {
    await logout();
    await router.invalidate();
    await router.navigate({ to: "/login" });
  }

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 4);

    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });

    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <header
      className={cn(
        "sticky top-0 z-30 flex h-16 items-center gap-sp-5 bg-surface-0/85 px-sp-8 backdrop-blur-md transition-colors duration-200",
        // The rule is permanent now, as it is in the portal. Fading it in on scroll meant the bar
        // had no bottom edge at rest while the rail beside it had a full-height one, so the two
        // did not meet at the corner.
        scrolled ? "border-b border-stroke-default" : "border-b border-stroke-subtle",
      )}
    >
      <Sheet open={mobileNavOpen} onOpenChange={setMobileNavOpen}>
        <SheetTrigger asChild>
          <button
            type="button"
            aria-label={t("shell.openNavigation")}
            className="inline-flex size-9 shrink-0 items-center justify-center rounded-r-3 text-ink-3 transition-colors hover:bg-surface-2 hover:text-ink-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring lg:hidden"
          >
            <PanelLeft className="size-4" aria-hidden="true" />
          </button>
        </SheetTrigger>

        <SheetContent side="left" className="w-[min(88vw,320px)] p-0">
          <SheetHeader className="sr-only">
            <SheetTitle>Navigation</SheetTitle>
            <SheetDescription>Navigate the {BRAND.name}.</SheetDescription>
          </SheetHeader>

          <SidebarContent className="flex" onNavigate={() => setMobileNavOpen(false)} />
        </SheetContent>
      </Sheet>

      {/* The destination's own glyph, on the portal's plate. The bar carried a title and a
          subtitle and nothing else on the leading side, which on a wide screen is two lines of
          text floating in a great deal of nothing. Hidden below sm, where width is genuinely
          scarce and the mobile nav trigger already occupies that corner. */}
      {Icon ? <IconFrame icon={Icon} tone="strong" className="hidden sm:inline-flex" /> : null}

      <div className="min-w-0 flex-1">
        <h1 className="t-title-2 truncate text-ink-1">
          {meta ? t(meta.titleKey) : BRAND.shortName}
        </h1>
        {meta ? (
          <p className="t-caption hidden truncate text-ink-4 sm:block">{t(meta.subtitleKey)}</p>
        ) : null}
      </div>

      {/*
        THE TRAILING CLUSTER, reorganised to match the customer portal.

        It was: a name/role text block, an avatar, a hairline, then language, theme and a bare
        sign-out IconButton — six things in a row, with the one destructive control among them
        unlabelled and adjacent to the theme toggle. The hairline was there because the two kept
        being confused, which is a note that the layout was wrong rather than a fix for it.

        Now it reads the same way the portal's does, in the same order: an assurance chip, the two
        view settings, then everything about YOU behind a single account control that has to be
        opened before anything can be fired. Sign-out lives inside it, last, under a divider.
      */}
      <div className="flex min-w-0 items-center gap-sp-4">
        <div className="hidden items-center md:flex">
          <Token>
            <Lock className="size-[10px]" aria-hidden="true" />
            {t("shell.secure")}
          </Token>
        </div>

        <LanguageToggle />
        <ThemeToggle />

        <AccountMenu
          name={account.name}
          email={account.email}
          role={account.role}
          initials={account.initials}
          backendRole={session?.role}
          onSignOut={() => void onSignOut()}
        />
      </div>
    </header>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-screen bg-surface-0 lg:ps-64">
      <AppTopbar />
      {/* Global loading signal for route transitions and any in-flight query. */}
      <RouteProgress />
      <main className="mx-auto w-full max-w-[1440px] px-sp-8 py-sp-9 pb-sp-12">{children}</main>
    </div>
  );
}

/**
 * A band of a page.
 *
 * `index` staggers the mount animation. Every section used to carry `.rise` with no delay, so a
 * five-band page performed one synchronised 240ms lurch; a 40ms cascade reads as the page
 * assembling instead. Capped at 4 so a long page never makes the reader wait on its last band,
 * and neutralised entirely by the `prefers-reduced-motion` block in styles.css.
 */
export function PageSection({
  children,
  className,
  index = 0,
}: {
  children: ReactNode;
  className?: string | undefined;
  index?: number | undefined;
}) {
  return (
    <section
      className={cn("rise mb-sp-7 last:mb-0", className)}
      style={{ "--rise-delay": `${Math.min(index, 4) * 40}ms` } as React.CSSProperties}
    >
      {children}
    </section>
  );
}
