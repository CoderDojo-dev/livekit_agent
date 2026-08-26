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
   * Presence de la couronne orbitale, 0..1 — l'etat de REPOS uniquement.
   *
   * The resting orb is the first thing a customer sees and the thing they look
   * at longest, and a lit sphere turning about its own axis shows a viewer
   * nothing: a sphere is rotationally symmetric, so its spin is invisible
   * unless something breaks the symmetry. That is the whole of why the idle
   * scene read as "just a turning circle".
   *
   * This drives a second, non-spherical element — a pair of hairline rings on
   * a slowly precessing tilted plane, with a light travelling around them —
   * plus a specular highlight gliding over the body and a slow breath in its
   * radius. All three are multiplied by this value, so they exist ONLY at rest
   * and are already gone by the time a call opens: every in-call state below
   * sets it to 0, and the renderer interpolates towards the target like every
   * other uniform, which makes the crown retract as the call connects rather
   * than being cut.
   */
  halo: number;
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
   */
  disconnected: {
    // RETUNED FOR THE CROWN (see `halo` below).
    //
    // radius 0.88 -> 0.72. Measured against a real render, 0.88 put the
    // silhouette at ~0.58 of the canvas half-extent, which left the rings
    // nowhere to go: at any radius that cleared the body they were within a
    // few pixels of the canvas edge and clipped. A resting object should not
    // fill its frame anyway - the space around it is what makes it read as an
    // object on display rather than a texture.
    //
    // noise 0.022 -> 0.012 and frequency 3.6 -> 5.4: the previous pass took
    // this from "potato" to "stone"; this one takes it to POLISHED. Coarse
    // displacement is what was reading as mottling, and mottling is the one
    // thing that stops a sphere looking manufactured.
    //
    // rim 0.9 -> 1.05 and structureAmount 0.16 -> 0.10: with less surface
    // incident there is less to distract from the lit edge, so the silhouette
    // does the work of separating the orb from the page.
    radius: 0.72,
    luminance: 0.52,
    noise: 0.012,
    frequency: 5.4,
    speed: 0.05,
    rim: 1.05,
    structure: 0, // Plane
    structureAmount: 0.1,
    pulse: 0.011,
    halo: 1,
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
    halo: 0,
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
    halo: 0,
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
    halo: 0,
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
    halo: 0,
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
    halo: 0,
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
    halo: 0,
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
    halo: 0,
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
    halo: 0,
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
