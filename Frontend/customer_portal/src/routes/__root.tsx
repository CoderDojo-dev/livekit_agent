import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Outlet, createRootRouteWithContext, HeadContent, Scripts } from "@tanstack/react-router";
import { useEffect, type CSSProperties, type ReactNode } from "react";
import { Toaster } from "sonner";

import appCss from "../styles.css?url";
// The 404 and error screens are the ROUTER's defaults now (src/router.tsx), so
// every route gets them and not just this one. Named here as well because a
// root-route option still takes precedence over the default and the root is
// where a shell-level failure lands.
import { RouteError, RouteNotFound } from "@/components/portal/route-boundaries";
import { brand, pageTitle } from "@/lib/copy";
import { PREFERENCES_BOOT_SCRIPT, syncPreferences } from "@/lib/preferences";

export const Route = createRootRouteWithContext<{ queryClient: QueryClient }>()({
  head: () => ({
    meta: [
      { charSet: "utf-8" },
      { name: "viewport", content: "width=device-width, initial-scale=1" },
      { title: pageTitle() },
      {
        name: "description",
        content:
          "A monochrome customer portal for voice support: talk to the assistant, track requests, and manage your account.",
      },
      { name: "author", content: brand.name },
      { property: "og:title", content: brand.name },
      {
        property: "og:description",
        content: "Private voice support that respects your time.",
      },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
    links: [
      {
        rel: "stylesheet",
        href: appCss,
      },
      { rel: "preconnect", href: "https://fonts.googleapis.com" },
      { rel: "preconnect", href: "https://fonts.gstatic.com", crossOrigin: "anonymous" },
      {
        rel: "stylesheet",
        href: "https://fonts.googleapis.com/css2?family=Geist:wght@400;500;600;700&family=Geist+Mono:wght@400;500&display=swap",
      },
      { rel: "icon", href: "/favicon.svg", type: "image/svg+xml" },
      {
        rel: "icon",
        href: "/favicon-dark.svg",
        type: "image/svg+xml",
        media: "(prefers-color-scheme: dark)",
      },
      { rel: "icon", href: "/favicon.ico", sizes: "32x32" },
      { rel: "apple-touch-icon", href: "/apple-touch-icon.png" },
    ],
  }),
  shellComponent: RootShell,
  component: RootComponent,
  notFoundComponent: RouteNotFound,
  errorComponent: RouteError,
});

function RootShell({ children }: { children: ReactNode }) {
  return (
    /*
      The head script below stamps the preference attributes on this element
      before React hydrates. The server cannot know them - localStorage is a
      client fact - so the mismatch is by design and React must be told to
      stop reporting it. Without this the console carries a hydration error on
      every single page load.
    */
    /*
      lang and dir are the SERVER's best guess and nothing more. The real values are written by
      the boot script below, synchronously, from localStorage — which the server cannot read. They
      are left as en/ltr here so a crawler and a no-JS reader get a sane document, and
      suppressHydrationWarning (see above) already covers the mismatch when the stored locale is
      Arabic. Do not try to "fix" this by computing the locale on the server: there is nothing to
      compute it from.
    */
    <html lang="en" dir="ltr" suppressHydrationWarning>
      <head>
        {/*
          Pre-paint preferences: reads localStorage synchronously so a
          light-theme user never sees a dark flash and so density, text size
          and reduced motion survive a reload instead of reverting to the
          defaults. The one inline script in the app; the stylesheet link
          below has not loaded yet, so no paint has happened.
        */}
        <script dangerouslySetInnerHTML={{ __html: PREFERENCES_BOOT_SCRIPT }} />
        <HeadContent />
      </head>
      <body>
        {children}
        <Scripts />
      </body>
    </html>
  );
}

function RootComponent() {
  const { queryClient } = Route.useRouteContext();

  /*
   * Fallback for the head script: if it was blocked (CSP, an extension) the
   * document carries no preference attributes at all. Running once on mount
   * costs nothing and guarantees the settings are never silently inert.
   */
  useEffect(() => {
    syncPreferences();
  }, []);

  return (
    <QueryClientProvider client={queryClient}>
      {/* Required: nested routes render here. Removing <Outlet /> breaks all child routes. */}
      <Outlet />
      <Toaster
        position="bottom-right"
        // Token-aligned: sonner draws with these CSS variables, so no hex value
        // enters the codebase and the toast inherits surface/stroke/ink exactly.
        style={
          {
            "--normal-bg": "var(--surface-2)",
            "--normal-text": "var(--ink-1)",
            "--normal-border": "var(--stroke-default)",
          } as CSSProperties
        }
        toastOptions={{ className: "t-ui rounded-r-3 shadow-elev-3" }}
      />
    </QueryClientProvider>
  );
}
