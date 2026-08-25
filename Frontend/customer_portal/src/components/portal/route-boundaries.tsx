import { Link, useRouter } from "@tanstack/react-router";
import { useEffect } from "react";

import { Button, Card } from "@/components/portal/primitives";
import { useCopy } from "@/lib/copy";
import { reportLovableError } from "@/lib/lovable-error-reporting";

/**
 * components/portal/route-boundaries.tsx — the 404 and error screens, in ONE
 * place so every route gets the same pair.
 *
 * They used to live in __root.tsx, which meant the root route was the only
 * route that had them. TanStack does not inherit `errorComponent` down the tree:
 * `Match` resolves `route.options.errorComponent ?? router.options
 * .defaultErrorComponent`, and with neither set on /_portal or its children,
 * anything thrown inside the portal shell fell through to the router's built-in
 * fallback — the unstyled, untranslated "Something went wrong! [Show Error]"
 * block. It also reported nothing, so a real crash left no trace anywhere.
 *
 * Registering these as the router DEFAULTS (see src/router.tsx) is what makes
 * the branded screen and the error report apply to every route, present and
 * future, instead of to exactly one.
 */

export function RouteNotFound() {
  const copy = useCopy();
  return (
    <div className="flex min-h-screen items-center justify-center px-sp-8">
      <Card className="w-full max-w-[420px] text-center">
        <div className="t-mono-l text-ink-4">404</div>
        <h1 className="t-title-2 mt-sp-5 text-ink-1">{copy.errors.notFoundTitle}</h1>
        <p className="t-body mt-sp-3 text-ink-4">{copy.errors.notFoundBody}</p>
        <div className="mt-sp-8">
          <Link to="/">
            <Button variant="primary">{copy.errors.goHome}</Button>
          </Link>
        </div>
      </Card>
    </div>
  );
}

export function RouteError({ error, reset }: { error: Error; reset: () => void }) {
  const copy = useCopy();
  const router = useRouter();

  useEffect(() => {
    reportLovableError(error, { boundary: "tanstack_route_error_component" });
    // The report above only reaches the editor's telemetry hook. A developer
    // reading the browser console needs the stack too, and React does not
    // rethrow a boundary-caught error to window.onerror in production builds.
    console.error("[route error]", error);
  }, [error]);

  return (
    <div className="flex min-h-screen items-center justify-center px-sp-8">
      <Card className="w-full max-w-[420px] text-center">
        <h1 className="t-title-2 text-ink-1">{copy.errors.brokenTitle}</h1>
        <p className="t-body mt-sp-3 text-ink-4">{copy.errors.brokenBody}</p>
        {/* The message is the one thing that makes a bug report actionable.
            Hidden behind <details> so it never shouts at a customer, and shown
            only in development so a production visitor sees no internals. */}
        {import.meta.env.DEV ? (
          <details className="mt-sp-6 text-left">
            <summary className="t-caption cursor-pointer text-ink-5">{error.name}</summary>
            <pre className="t-mono-s mt-sp-3 max-h-48 overflow-auto whitespace-pre-wrap text-ink-4">
              {error.stack ?? error.message}
            </pre>
          </details>
        ) : null}
        <div className="mt-sp-8 flex justify-center gap-sp-4">
          <Button
            variant="primary"
            onClick={() => {
              router.invalidate();
              reset();
            }}
          >
            {copy.common.tryAgain}
          </Button>
          <a href="/">
            <Button variant="quiet">{copy.errors.goHome}</Button>
          </a>
        </div>
      </Card>
    </div>
  );
}
