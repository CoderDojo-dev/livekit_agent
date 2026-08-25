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
 * currently rendering. Two React instances.
 *
 * There is one react on disk, so the second copy comes from Vite's dev
 * pre-bundler. Optimized deps are served as
 * `/node_modules/.vite/deps/react.js?v=<browserHash>`, and `browserHash` is
 * recomputed whenever the optimizer learns of a dependency it had not already
 * bundled. Modules the page loaded BEFORE that roll stay pinned to the old
 * `?v=`; modules loaded after get the new one. Same file, two module records,
 * two `ReactSharedInternals` — and only one of them is rendering. The visible
 * symptom is either that crash or a burst of
 * "The file does not exist at .../deps/react.js?v=… which is in the optimize
 * deps directory", because the `?v=` a live page is still asking for no longer
 * names anything on disk.
 *
 * The customer portal hit this first and was hardened the same way; this file is
 * that fix carried across. The dashboard's exposure is not identical — it has no
 * `ssr: false` route, so its widest discovery window is narrower — but its
 * dependency surface is much larger (26 Radix packages, recharts, framer-motion,
 * embla), so there is more for the optimizer to discover late.
 *
 * @tanstack/react-start's Vite plugin EXCLUDES `@tanstack/react-start` and
 * `@tanstack/react-router` from pre-bundling. An excluded package is served as
 * raw ESM, so its dependency graph is invisible to the cold-start scanner and is
 * only walked when the BROWSER requests those files — which is why the TanStack
 * transitive entries below have to be named by hand.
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
 *
 * The Radix primitives are listed individually because that is how they are
 * published and imported — there is no barrel to name instead.
 */
export const APP_RUNTIME_DEPS = [
  "@tanstack/react-query",
  // /login only. It reaches the browser exactly when the auth backdrop mounts,
  // which is the tail of a page load — precisely the window where a late
  // discovery would roll browserHash under a live React tree.
  "@designcodeio/threeui",
  // The heavy visual packages: the ones most likely to be reached late, because
  // they load with a chart panel or a dialog rather than with the shell.
  "recharts",
  "framer-motion",
  "embla-carousel-react",
  "react-day-picker",
  "react-resizable-panels",
  "cmdk",
  "vaul",
  "input-otp",
  "react-hook-form",
  "lucide-react",
  "sonner",
  "zod",
  "clsx",
  "tailwind-merge",
  "class-variance-authority",
  "@radix-ui/react-accordion",
  "@radix-ui/react-alert-dialog",
  "@radix-ui/react-aspect-ratio",
  "@radix-ui/react-avatar",
  "@radix-ui/react-checkbox",
  "@radix-ui/react-collapsible",
  "@radix-ui/react-context-menu",
  "@radix-ui/react-dialog",
  "@radix-ui/react-dropdown-menu",
  "@radix-ui/react-hover-card",
  "@radix-ui/react-label",
  "@radix-ui/react-menubar",
  "@radix-ui/react-navigation-menu",
  "@radix-ui/react-popover",
  "@radix-ui/react-progress",
  "@radix-ui/react-radio-group",
  "@radix-ui/react-scroll-area",
  "@radix-ui/react-select",
  "@radix-ui/react-separator",
  "@radix-ui/react-slider",
  "@radix-ui/react-slot",
  "@radix-ui/react-switch",
  "@radix-ui/react-tabs",
  "@radix-ui/react-toggle",
  "@radix-ui/react-toggle-group",
  "@radix-ui/react-tooltip",
] as const;

/**
 * Imported by application code but deliberately NOT pre-bundled.
 *
 *  - react* — already included by the Lovable preset and by the Start plugin.
 *  - @tanstack/react-router, @tanstack/react-start — excluded by the Start
 *    plugin itself; listing them here would contradict it. Their transitive
 *    graph is covered by TANSTACK_TRANSITIVE_DEPS above, which is the whole
 *    point of this file.
 *  - vitest, @testing-library/* — test-only, never in the client graph.
 */
export const NOT_PRE_BUNDLED = [
  "react",
  "react-dom",
  "@tanstack/react-router",
  "@tanstack/react-start",
  "vitest",
  "@testing-library/react",
  "@testing-library/user-event",
  "@testing-library/jest-dom/vitest",
] as const;

export const OPTIMIZE_DEPS_INCLUDE: readonly string[] = [
  ...TANSTACK_TRANSITIVE_DEPS,
  ...APP_RUNTIME_DEPS,
];
