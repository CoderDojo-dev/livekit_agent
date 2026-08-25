/**
 * src/lib/optimize-deps.ts — BUILD configuration, not application code.
 *
 * Consumed by `vite.config.ts` (the `optimizeDeps.include` list) and asserted by
 * `optimize-deps.test.ts`. It lives under src/ so that both the config and the
 * test read ONE list and so that `tsc --noEmit` covers it. Nothing in the app
 * imports it, so it never reaches the client bundle.
 *
 * WHY THE LIST EXISTS — "Cannot read properties of null (reading 'useContext')"
 * ---------------------------------------------------------------------------
 * React 19's `useContext` is `resolveDispatcher().useContext(Context)`, and
 * `resolveDispatcher()` returns `ReactSharedInternals.H`. Reading `.useContext`
 * off null means H was null: the module calling the hook is NOT the React module
 * that is currently rendering. Two React instances.
 *
 * There is exactly one react on disk, so the second copy came from Vite's dev
 * pre-bundler. Optimized deps are served as
 * `/node_modules/.vite/deps/react.js?v=<browserHash>`, and `browserHash` is
 * recomputed every time the optimizer learns of a dependency it had not already
 * bundled. Modules the page loaded BEFORE that roll stay pinned to the old
 * `?v=`; modules loaded after get the new one. Same file, two module records,
 * two `ReactSharedInternals` — and only one of them is rendering.
 *
 * This app kept rolling the hash because @tanstack/react-start's Vite plugin
 * EXCLUDES `@tanstack/react-start` and `@tanstack/react-router` from
 * pre-bundling. An excluded package is served as raw ESM, so its dependency
 * graph is invisible to the cold-start scanner and is only walked when the
 * BROWSER requests those files. Measured on a cold cache, one page load left
 * `@tanstack/history`, `@tanstack/router-core/ssr/server` and `h3-v2` still
 * unbundled — they were discovered later, mid-session, under a live page.
 *
 * /assistant was where it surfaced because it is the only route with
 * `ssr: false`: its whole module graph, including the 1.2 MB LiveKit pair, is
 * fetched by the browser during hydration rather than arriving with the server
 * render. That is the widest window in the app for a discovery batch to land in
 * the middle of a React render, which is why the failure singled out that one
 * route and why it looked random.
 *
 * Naming every client runtime dependency here puts the complete set into the
 * single cold-start pass: nothing is discovered at request time, browserHash
 * cannot roll under a live page, and there is only ever one React instance.
 * Verified — with this list a cold start bundles all 22 entries before the
 * browser fetches a module; without it the set is still incomplete after a full
 * page load.
 */

/**
 * Packages the Start plugin excludes from pre-bundling, plus everything reached
 * only through them. The cold-start scanner cannot see past an excluded
 * package, so without these entries each one is discovered mid-flight.
 */
export const TANSTACK_TRANSITIVE_DEPS = [
  "@tanstack/router-core",
  "@tanstack/router-core/isServer",
  "@tanstack/router-core/ssr/client",
  "@tanstack/router-core/ssr/server",
  "@tanstack/history",
  "seroval",
  "h3-v2",
] as const;

/**
 * Third-party packages imported from application code. TanStack Start
 * auto-splits route components into `?tsr-split=component` chunks, so listing
 * these keeps them out of the discovery path however the splitter evolves.
 */
export const APP_RUNTIME_DEPS = [
  // /assistant only — the heaviest late graph in the app.
  "@livekit/components-react",
  "livekit-client",
  // /login and /signup only. It reaches the browser exactly when the auth
  // backdrop mounts, which is the tail of a page load — precisely the window
  // where a late discovery would roll browserHash under a live React tree.
  "@designcodeio/threeui",
  "@tanstack/react-query",
  "motion/react",
  "lucide-react",
  "sonner",
  "zod",
  "clsx",
  "tailwind-merge",
] as const;

/**
 * Imported by application code but deliberately NOT pre-bundled.
 *
 *  - react* — already included by the Lovable preset and by the Start plugin.
 *  - @tanstack/react-router, @tanstack/react-start — excluded by the Start
 *    plugin itself; listing them here would contradict it. Their transitive
 *    graph is covered by TANSTACK_TRANSITIVE_DEPS above, which is the whole
 *    point of this file.
 *  - vitest — test-only, never in the client graph.
 */
export const NOT_PRE_BUNDLED = [
  "react",
  "react-dom",
  "@tanstack/react-router",
  "@tanstack/react-start",
  "vitest",
] as const;

export const OPTIMIZE_DEPS_INCLUDE: readonly string[] = [
  ...TANSTACK_TRANSITIVE_DEPS,
  ...APP_RUNTIME_DEPS,
];
