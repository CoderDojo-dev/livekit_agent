/**
 * lib/orb-config.ts — chapitre 25. La machine a neuf etats de l'Orbe.
 * Chaque etat definit une cible d'uniformes. Le rendu interpole vers la cible.
 */
export type OrbState =
  | "disconnected"
  | "connecting"
  | "preConnect"
  | "initializing"
  | "idle"
  | "listening"
  | "thinking"
  | "speaking"
  | "failed";

export type OrbUniformTarget = {
  /** rayon de la sphere, unites monde */
  radius: number;
  /** luminance de surface, 0..1, achromatique */
  luminance: number;
  /** amplitude du deplacement de bruit */
  noise: number;
  /** frequence du bruit */
  frequency: number;
  /** vitesse d'evolution temporelle */
  speed: number;
  /** intensite du liseré de Fresnel */
  rim: number;
  /** mode de champ de structure, 0..5 */
  structure: number;
  /** intensite du champ de structure */
  structureAmount: number;
  /** amplitude de la pulsation spherique */
  pulse: number;
  /**
   * Presence du TRAITEMENT DE REPOS, 0..1 — l'etat de REPOS uniquement.
   *
   * The resting orb is the first thing a customer sees and the thing they look
   * at longest, and a lit sphere turning about its own axis shows a viewer
   * nothing: a sphere is rotationally symmetric, so its spin is invisible
   * unless something breaks the symmetry. That is why the idle scene read as
   * "just a turning circle".
   *
   * Two answers to that were tried and both were wrong. Hairline rings in ORBIT
   * around the body: an element beside the orb is not the orb, and it read as
   * decoration bolted on. Then blending the body towards a rounded octahedron:
   * more edges for the surface noise to catch on, and worse again.
   *
   * Three answers to that were tried and all three were wrong, each by adding
   * polish: hairline rings in ORBIT around the body, then blending it towards a
   * rounded octahedron, then sanding it to a smooth sphere. The look actually
   * wanted was the opposite — a dark, densely granulated mass, the same
   * treatment one of the in-call states already wears.
   *
   * So this value no longer touches the surface at all. It gates the two things
   * that are still rest-only: the specular sheen gliding over the body and the
   * slow breath in its radius. Every in-call state below sets it to 0 and the
   * renderer interpolates towards the target like every other uniform, so both
   * retract as the call connects rather than being cut.
   */
  rest: number;
  /** duree d'interpolation vers cet etat, ms */
  transition: number;
};

export const ORB_STATES: Record<OrbState, OrbUniformTarget> = {
  /*
   * THE RESTING STATE — the one a customer looks at longest, and the one that
   * was reading as a still photograph of a lumpy grey rock.
   *
   * Four changes, all of them about the same thing: a resting object should
   * look FINISHED, not unfinished.
   *   - `noise` halved and `frequency` more than doubled: the displacement was
   *     a few big soft lumps, which is what made it a potato. Shallower and
   *     finer is a polished stone.
   *   - `luminance` up by half. At 0.34 against a near-black page the orb read
   *     as switched off, which is the wrong thing for "Ready when you are".
   *   - `rim` up to 0.9, so the fresnel draws a real lit edge and the silhouette
   *     separates from the page instead of dissolving into it.
   *   - `radius` up slightly for presence, still leaving room for the CSS
   *     atmosphere behind the canvas.
   * The life comes from the constant slow axial spin in the renderer, not from
   * `speed`, which is now lower so the surface does not boil while it turns.
   *
   * A later pass replaced the sphere at rest with a rounded octahedron -- see
   * `rest` above for why -- which is what finally answered "just a turning
   * circle": the outline itself now changes as it turns.
   */
  disconnected: {
    // THE GRANULAR BODY. This is the look asked for by reference to one of the
    // in-call states, and it is the opposite of the two passes before it: those
    // chased "polished" -- rings, then facets, then a smooth sphere -- and the
    // answer was a dark, densely textured mass all along.
    //
    // The numbers sit near `failed` (the most heavily textured state in the
    // table) rather than being copied from it, because the two want different
    // things from the same surface:
    //   - `speed` 0.20 -> 0.10 and `pulse` 0.008: `failed` churns, and a resting
    //     object should drift. The animation has to stay slow enough to watch.
    //   - `rim` 0.44 -> 0.62: a dark body needs enough lit edge to hold a
    //     silhouette against a near-black page, without the hard white outline
    //     that a high fresnel draws.
    //   - `radius` 0.86, a little larger, because this is the screen's subject.
    //
    // structure 4 (Cracks) is what draws the bright filaments through the
    // granulation; `structureAmount` is high because that tracery IS the look,
    // and `noise` + `frequency` are what roughen the silhouette so the edge
    // reads as a mass rather than as a circle.
    radius: 0.86,
    luminance: 0.42,
    noise: 0.22,
    frequency: 5.4,
    speed: 0.1,
    rim: 0.62,
    structure: 4, // Cracks
    structureAmount: 0.68,
    pulse: 0.008,
    rest: 1,
    transition: 640,
  },
  connecting: {
    radius: 0.86,
    luminance: 0.46,
    noise: 0.07,
    frequency: 2.4,
    speed: 0.28,
    rim: 0.66,
    structure: 1, // Ring
    structureAmount: 0.38,
    pulse: 0.03,
    rest: 0,
    transition: 420,
  },
  preConnect: {
    radius: 0.88,
    luminance: 0.52,
    noise: 0.06,
    frequency: 2.1,
    speed: 0.22,
    rim: 0.72,
    structure: 2, // Bands
    structureAmount: 0.3,
    pulse: 0.026,
    rest: 0,
    transition: 420,
  },
  initializing: {
    radius: 0.9,
    luminance: 0.58,
    noise: 0.09,
    frequency: 3.1,
    speed: 0.36,
    rim: 0.78,
    structure: 3, // Grid
    structureAmount: 0.44,
    pulse: 0.034,
    rest: 0,
    transition: 320,
  },
  idle: {
    radius: 0.92,
    luminance: 0.62,
    noise: 0.05,
    frequency: 1.9,
    speed: 0.14,
    rim: 0.8,
    structure: 0, // Plane
    structureAmount: 0.16,
    pulse: 0.02,
    rest: 0,
    transition: 520,
  },
  listening: {
    radius: 0.98,
    luminance: 0.76,
    noise: 0.12,
    frequency: 2.8,
    speed: 0.42,
    rim: 0.96,
    structure: 1, // Ring
    structureAmount: 0.52,
    pulse: 0.05,
    rest: 0,
    transition: 240,
  },
  thinking: {
    radius: 0.88,
    luminance: 0.68,
    noise: 0.16,
    frequency: 4.2,
    speed: 0.62,
    rim: 0.86,
    structure: 3, // Grid
    structureAmount: 0.6,
    pulse: 0.018,
    rest: 0,
    transition: 240,
  },
  speaking: {
    radius: 1.02,
    luminance: 0.88,
    noise: 0.2,
    frequency: 3.4,
    speed: 0.78,
    rim: 1.0,
    structure: 2, // Bands
    structureAmount: 0.66,
    pulse: 0.07,
    rest: 0,
    transition: 180,
  },
  failed: {
    radius: 0.8,
    luminance: 0.4,
    noise: 0.24,
    frequency: 5.6,
    speed: 0.2,
    rim: 0.44,
    structure: 4, // Cracks
    structureAmount: 0.72,
    pulse: 0.008,
    rest: 0,
    transition: 320,
  },
};

/** 25.6 geometrie : 320 au repos, 240 en appel, 160 en mobile. */
export const ORB_SIZE = { rest: 320, call: 240, mobile: 160 } as const;

export const ORB_ACTIVE_STATES: readonly OrbState[] = [
  "preConnect",
  "initializing",
  "idle",
  "listening",
  "thinking",
  "speaking",
];
