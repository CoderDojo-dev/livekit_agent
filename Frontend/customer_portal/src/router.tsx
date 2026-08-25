import { QueryClient } from "@tanstack/react-query";
import { createRouter } from "@tanstack/react-router";

import { RouteError, RouteNotFound } from "./components/portal/route-boundaries";
import { routeTree } from "./routeTree.gen";

export const getRouter = () => {
  const queryClient = new QueryClient();

  const router = createRouter({
    routeTree,
    context: { queryClient },
    scrollRestoration: true,
    defaultPreloadStaleTime: 0,
    /*
     * TanStack does not inherit these down the route tree: every match resolves
     * `route.options.errorComponent ?? router.options.defaultErrorComponent`.
     * Declaring them on the root route alone therefore covered the root route
     * alone, and a throw anywhere inside /_portal fell through to the router's
     * built-in fallback — unstyled, untranslated, and reported nowhere.
     * Registering them here is what makes every route, present and future, fail
     * into the branded screen and emit an error report.
     */
    defaultErrorComponent: RouteError,
    defaultNotFoundComponent: RouteNotFound,
  });

  return router;
};
