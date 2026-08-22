import { createContext, useContext } from "react";

/**
 * components/shell/scene-root.ts — the element a full-bleed backdrop belongs in.
 *
 * The assistant's field needs to fill the CONTENT AREA edge to edge: past the
 * page padding, but never under the rail or the top bar. Three placements were
 * tried before this one, and the first two are why the context exists:
 *
 *  - INSIDE THE ROUTE (`absolute inset-0`). Positions against the route root,
 *    which sits inside <main>'s padding — so the field stopped a page-gutter
 *    short on all four sides and read as a rectangle of texture laid on the
 *    page rather than as the page itself.
 *  - PORTALLED TO <body> (`fixed inset-0`). Escapes the padding, but spans the
 *    raw VIEWPORT: the aurora and the scan centre on a box 256px wider than the
 *    content area, so the whole scene reads as shifted toward the rail, and the
 *    prompt chips on the leading side land underneath it. Plain `fixed` was
 *    also not an option — <TabPanel> animates `y`, and a transformed ancestor
 *    turns `fixed` back into `absolute`.
 *  - PORTALLED TO <main> (this). <main> IS the content area, so `absolute
 *    inset-0` against it is exactly right by construction rather than by
 *    arithmetic, it re-centres itself when the rail collapses, and <main>'s own
 *    `overflow-hidden` clips it for free.
 *
 * Its own module, and not a `.tsx`, for the same reason participant-name.ts is:
 * a context and its hook are not components, and exporting them beside one
 * breaks react-refresh for the whole file.
 */
const SceneRootContext = createContext<HTMLElement | null>(null);

/** The <main> element, once it has mounted. `null` on the first render. */
export const useSceneRoot = () => useContext(SceneRootContext);
export const SceneRootProvider = SceneRootContext.Provider;
