import { useState, type ReactNode } from "react";
import { PortalRail } from "./portal-rail";
import { PortalTopbar } from "./portal-topbar";
import { PortalTabbar } from "./portal-tabbar";
import { SceneRootProvider } from "./scene-root";
import { cn } from "@/lib/utils";

/**
 * components/shell/portal-shell.tsx — chapitre 10.
 * Rail fixe, barre superieure collante, une seule zone de defilement.
 */
export function PortalShell({ children, scene = false }: { children: ReactNode; scene?: boolean }) {
  const [collapsed, setCollapsed] = useState(false);
  /*
   * <main> published to the tree, so a full-bleed backdrop can portal INTO the
   * content area rather than into the body. State, not a ref: a ref would not
   * re-render the consumer when the element mounts, and the backdrop has to
   * wait for a real node before it can position against one. See
   * components/shell/scene-root.ts for why the other two placements failed.
   */
  const [sceneRoot, setSceneRoot] = useState<HTMLElement | null>(null);

  return (
    <div className="min-h-screen">
      <PortalRail collapsed={collapsed} onToggle={() => setCollapsed((v) => !v)} />
      <PortalTabbar />
      <div
        className={cn(
          "flex flex-col transition-[padding] duration-300",
          scene ? "h-screen overflow-hidden" : "min-h-screen",
          collapsed ? "lg:ps-16" : "lg:ps-64",
        )}
      >
        <PortalTopbar />
        <main
          ref={setSceneRoot}
          className={cn(
            // `relative` so an absolutely positioned backdrop resolves against
            // this box, and `isolate` so its negative z-index stays contained
            // here instead of escaping to the nearest ancestor stacking context
            // and sliding under the page background.
            "relative isolate flex-1",
            scene
              ? "flex min-h-0 flex-col overflow-hidden px-sp-8 py-sp-7"
              : "mx-auto w-full max-w-6xl px-sp-8 py-sp-9 pb-20 lg:pb-sp-12",
          )}
        >
          <SceneRootProvider value={sceneRoot}>{children}</SceneRootProvider>
        </main>
      </div>
    </div>
  );
}
