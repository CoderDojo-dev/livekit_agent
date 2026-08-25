// @lovable.dev/vite-tanstack-config already includes the following — do NOT add them manually
// or the app will break with duplicate plugins:
//   - TanStack devtools (dev-only, first), tanstackStart, viteReact, tailwindcss, tsConfigPaths,
//     nitro (build-only using cloudflare as a default target), VITE_* env injection, @ path alias,
//     React/TanStack dedupe, error logger plugins, and sandbox detection (port/host/strictPort).
// You can pass additional config via defineConfig({ vite: { ... }, etc... }) if needed.
import { defineConfig } from "@lovable.dev/vite-tanstack-config";

// The include list and the full explanation of why it is not optional live in
// src/lib/optimize-deps.ts, next to the test that keeps it complete.
import { OPTIMIZE_DEPS_INCLUDE } from "./src/lib/optimize-deps.ts";

export default defineConfig({
  tanstackStart: {
    // Redirect TanStack Start's bundled server entry to src/server.ts (our SSR error wrapper).
    // nitro/vite builds from this
    server: { entry: "server" },
  },
  vite: {
    /*
     * Pre-bundle the COMPLETE client dependency set in the cold-start pass.
     * Anything discovered later rolls Vite's `browserHash`, which republishes
     * react.js under a new `?v=` and leaves a live page holding two React
     * module instances — the "Cannot read properties of null (reading
     * 'useContext')" crash that /assistant used to hit at random.
     */
    optimizeDeps: {
      include: [...OPTIMIZE_DEPS_INCLUDE],
    },
    resolve: {
      /*
       * The half of the guarantee that also holds for `build` and for the SSR
       * graph, where the pre-bundler is not involved at all.
       *
       * `react-dom/client` is a subpath: the preset dedupes `react-dom`, but a
       * subpath specifier resolves independently and needs naming of its own.
       * The LiveKit pair is deduped because `Room`, `RoomEvent` and `Track` are
       * compared by identity — two copies would break `instanceof` and the
       * event enums silently rather than loudly.
       */
      dedupe: ["react-dom/client", "@livekit/components-react", "livekit-client"],
    },
  },
});
