import { useEffect } from "react";
import { Outlet, createFileRoute, redirect, useRouterState } from "@tanstack/react-router";
import { useIsFetching } from "@tanstack/react-query";
import { setActiveAccount } from "@/lib/preferences";
import { usePortalSession } from "@/lib/use-portal-session";
import { PortalShell } from "@/components/shell/portal-shell";
import { TabPanel, TopProgress } from "@/components/portal/data";
import { getSession } from "@/lib/api/auth.server";

export const Route = createFileRoute("/_portal")({
  // UX gate only. The security boundary is authedMiddleware on each server function
  // (see src/lib/api/middleware.ts).
  beforeLoad: async ({ location }) => {
    const session = await getSession();
    if (!session) {
      throw redirect({ to: "/login", search: { redirect: location.href } });
    }
    // The cookie carries the bearer's lifetime. business-api revalidates the
    // session row on every request anyway, so a locally expired cookie can
    // only produce a shell full of 401s. Bounce it here instead.
    if (session.exp * 1000 <= Date.now()) {
      throw redirect({ to: "/logout", search: { reason: "expired" } });
    }
    return { session };
  },
  component: PortalLayout,
});

function PortalLayout() {
  const session = usePortalSession();
  /*
   * Bind the preference store to whoever is signed in.
   *
   * Preferences are per ACCOUNT, not per browser: two people on one machine — or one person
   * testing two pilot logins, which is the normal case here — must not inherit each other's
   * language, theme and density. This is also what writes the pointer the pre-paint script reads,
   * so the next load applies the right language before the first frame instead of after it.
   */
  const customerId = session?.customerId;
  useEffect(() => {
    setActiveAccount(customerId ?? null);
  }, [customerId]);

  const navigating = useRouterState({ select: (s) => s.status === "pending" });
  const fetching = useIsFetching() > 0;
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const scene = pathname === "/assistant";
  return (
    <PortalShell scene={scene}>
      <TopProgress active={navigating || fetching} />
      <TabPanel id={pathname} className={scene ? "min-h-0 flex-1" : undefined}>
        <Outlet />
      </TabPanel>
    </PortalShell>
  );
}
