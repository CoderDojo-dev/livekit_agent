/**
 * components/orb/orb-renderer.ts — WebGL2 raymarching, chapitre 26.
 * Strictement achromatique : la couleur finale est vec3(l), donc R === G === B.
 */
import { ORB_STATES, type OrbState, type OrbUniformTarget } from "@/lib/orb-config";

const VERT = `#version 300 es
in vec2 a_pos;
void main() { gl_Position = vec4(a_pos, 0.0, 1.0); }
`;

const FRAG = `#version 300 es
precision highp float;

out vec4 fragColor;

uniform vec2  u_res;
uniform float u_time;
uniform float u_radius;
uniform float u_lum;
uniform float u_noise;
uniform float u_freq;
uniform float u_speed;
uniform float u_rim;
uniform float u_structure;
uniform float u_structureAmount;
uniform float u_pulse;
uniform float u_level;
uniform float u_dpr;
// 1.0 on the dark theme, 0.0 on the light one. The orb is a LIT OBJECT, so it
// cannot be theme-agnostic: on a near-black page it is light emerging from the
// dark, and on a near-white page it has to be a dark body catching light, or it
// is invisible. See the output block at the foot of main().
uniform float u_dark;
// Radians per second the surface turns about its own axis.
uniform float u_spin;
// Presence of the resting crown, 0..1. See the halo target in lib/orb-config.ts:
// it is 1 only in the disconnected state and 0 in every state a call can reach,
// so everything it multiplies is rest-only by construction and retracts smoothly
// as the call connects.
uniform float u_halo;

// ---- rotation about Y ------------------------------------------------------
// Applied to the SAMPLE POINT, so the displacement field and the structure
// field turn together and the orb reads as one solid body rotating rather than
// as a sphere with a pattern sliding over it.
vec3 rotY(vec3 p, float a) {
  float c = cos(a);
  float s = sin(a);
  return vec3(c * p.x + s * p.z, p.y, -s * p.x + c * p.z);
}

// ---- bruit de valeur 3D ----------------------------------------------------
float hash(vec3 p) {
  p = fract(p * 0.3183099 + vec3(0.1, 0.2, 0.3));
  p *= 17.0;
  return fract(p.x * p.y * p.z * (p.x + p.y + p.z));
}

float vnoise(vec3 x) {
  vec3 i = floor(x);
  vec3 f = fract(x);
  f = f * f * (3.0 - 2.0 * f);
  return mix(
    mix(mix(hash(i + vec3(0,0,0)), hash(i + vec3(1,0,0)), f.x),
        mix(hash(i + vec3(0,1,0)), hash(i + vec3(1,1,0)), f.x), f.y),
    mix(mix(hash(i + vec3(0,0,1)), hash(i + vec3(1,0,1)), f.x),
        mix(hash(i + vec3(0,1,1)), hash(i + vec3(1,1,1)), f.x), f.y),
    f.z);
}

float fbm(vec3 p) {
  float a = 0.5;
  float s = 0.0;
  for (int i = 0; i < 4; i++) {
    s += a * vnoise(p);
    p *= 2.02;
    a *= 0.5;
  }
  return s;
}

// ---- pulsation spherique ---------------------------------------------------
float sphericalPulse(vec3 p, float t) {
  float lat = asin(clamp(p.y / max(length(p), 1e-4), -1.0, 1.0));
  float lon = atan(p.z, p.x);
  float a = sin(lat * 3.0 - t * 1.2);
  float b = sin(lon * 2.0 + t * 0.9);
  return (a * b) * 0.5;
}

// ---- champ de structure : six modes ---------------------------------------
// 0 Plane, 1 Ring, 2 Bands, 3 Grid, 4 Cracks, 5 Dust
float structureField(vec3 p, float mode, float t) {
  float m = floor(mode + 0.5);
  if (m < 0.5) {
    // Plane : une nappe horizontale lente
    return smoothstep(0.30, 0.0, abs(p.y - sin(t * 0.25) * 0.12));
  } else if (m < 1.5) {
    // Ring : un anneau equatorial qui respire
    float r = length(p.xz);
    return smoothstep(0.16, 0.0, abs(r - (0.62 + sin(t * 1.4) * 0.05))) *
           smoothstep(0.45, 0.0, abs(p.y));
  } else if (m < 2.5) {
    // Bands : bandes latitudinales en defilement
    return 0.5 + 0.5 * sin(p.y * 16.0 - t * 2.6);
  } else if (m < 3.5) {
    // Grid : maille meridiens x paralleles
    float lon = atan(p.z, p.x);
    float lat = asin(clamp(p.y, -1.0, 1.0));
    float a = 0.5 + 0.5 * sin(lon * 12.0 + t * 1.1);
    float b = 0.5 + 0.5 * sin(lat * 12.0 - t * 0.7);
    return max(pow(a, 6.0), pow(b, 6.0));
  } else if (m < 4.5) {
    // Cracks : fractures anguleuses, reservees a l'echec
    float n = fbm(p * 4.0 + t * 0.15);
    return smoothstep(0.02, 0.0, abs(n - 0.5)) * 1.4;
  }
  // Dust : granulation fine et instable
  return step(0.86, fract(hash(floor(p * 60.0)) + t * 0.35));
}

// ---- couronne orbitale (etat de repos) -------------------------------------
//
// TWO HAIRLINE RINGS ON A PRECESSING TILTED PLANE.
//
// Analytic ray/plane intersection, deliberately NOT a torus in orbSDF. The
// march runs up to 96 steps per pixel and the normal costs six more evaluations
// on top; folding a torus into the distance function would have paid all of
// that for a shape whose exact hit point one divide already gives us. It also
// hands us the distance along the ray for free, which is what lets the body
// occlude the ring correctly instead of the ring being painted over it.
//
// ringDist is that distance, returned so main() can decide whether this
// pixel's ring passes in front of the body or behind it.
float ringField(vec3 ro, vec3 rd, float t, out float ringDist) {
  ringDist = 1e9;

  // The plane's normal leans towards the camera (+z) so the crown always reads
  // as an OPEN ellipse, and precesses gently around that lean so the opening
  // breathes. A normal that swung through the view axis would collapse the
  // rings to a straight line twice a cycle, which looks like a glitch.
  float prec = t * 0.11;
  vec3 nrm = normalize(vec3(0.26 * sin(prec), 0.74, 0.56 + 0.10 * cos(prec)));

  float denom = dot(rd, nrm);
  if (abs(denom) < 1e-4) return 0.0;
  float tp = -dot(ro, nrm) / denom;
  if (tp <= 0.0) return 0.0;

  vec3 q = ro + rd * tp;
  float r = length(q);
  ringDist = tp;

  // Radii measured off a real render, not guessed. World units map to the
  // canvas half-extent at roughly 0.66, so with the resting body at 0.72 the
  // rings below land at ~0.63 and ~0.73 of the half-extent: clear of the
  // silhouette, and a quarter of the frame short of the canvas edge, which is
  // the margin the first attempt did not leave itself and got clipped for.
  float inner = smoothstep(0.022, 0.0, abs(r - 0.95));
  float outer = smoothstep(0.015, 0.0, abs(r - 1.10)) * 0.62;
  float ring = inner + outer;
  if (ring <= 0.0) return 0.0;

  // A LIGHT TRAVELLING AROUND THE RING.
  //
  // This is the part that actually answers "it is just a turning circle". A
  // ring, like the sphere it surrounds, is rotationally symmetric: spinning it
  // about its own axis is invisible. Something has to break the symmetry before
  // any rotation can be seen at all, and one bright arc running the
  // circumference is the quietest thing that does.
  vec3 axisU = normalize(cross(nrm, vec3(0.0, 0.0, 1.0)));
  vec3 axisV = cross(nrm, axisU);
  float az = atan(dot(q, axisV), dot(q, axisU));
  float travel = pow(0.5 + 0.5 * cos(az - t * 0.55), 6.0);
  float base = 0.30 + 0.16 * (0.5 + 0.5 * sin(az * 2.0 + t * 0.2));

  return ring * (base + travel * 0.62);
}

// ---- SDF de l'orbe ---------------------------------------------------------
float orbSDF(vec3 p, float t) {
  // The sphere is rotation-invariant, so spinning the sample point costs one
  // sin/cos and turns the entire surface.
  vec3 q = rotY(p, t * u_spin);
  float base = length(p) - u_radius;
  float pulse = sphericalPulse(q, t) * u_pulse * (1.0 + u_level);
  float n = (fbm(q * u_freq + vec3(0.0, 0.0, t * u_speed)) - 0.5) * 2.0;
  float disp = n * u_noise * (0.65 + u_level * 0.9);
  float s = structureField(normalize(q + 1e-5), u_structure, t) * u_structureAmount * 0.045;
  return base + pulse + disp - s;
}

vec3 orbNormal(vec3 p, float t) {
  vec2 e = vec2(0.0018, 0.0);
  return normalize(vec3(
    orbSDF(p + e.xyy, t) - orbSDF(p - e.xyy, t),
    orbSDF(p + e.yxy, t) - orbSDF(p - e.yxy, t),
    orbSDF(p + e.yyx, t) - orbSDF(p - e.yyx, t)
  ));
}

void main() {
  vec2 uv = (gl_FragCoord.xy * 2.0 - u_res) / min(u_res.x, u_res.y);
  float t = u_time;

  vec3 ro = vec3(0.0, 0.0, 3.0);
  vec3 rd = normalize(vec3(uv, -1.85));

  float d = 0.0;
  float hit = 0.0;
  float closest = 1e9;
  vec3 pClosest = ro;
  vec3 p = ro;
  for (int i = 0; i < 96; i++) {
    p = ro + rd * d;
    float s = orbSDF(p, t);
    if (s < closest) { closest = s; pClosest = p; }
    if (s < 0.0012) { hit = 1.0; break; }
    d += s * 0.82;
    if (d > 6.0) break;
  }

  // Couverture anti-aliasee : feathering sur ~1.5 pixel en espace uv.
  float px = 2.0 / min(u_res.x, u_res.y);
  float cov = hit > 0.5 ? 1.0 : 1.0 - smoothstep(0.0, px * 1.5, closest);

  float l = 0.0;

  if (cov > 0.004) {
    p = (hit > 0.5) ? p : pClosest;
    vec3 n = orbNormal(p, t);
    vec3 v = normalize(ro - p);
    vec3 key = normalize(vec3(-0.45, 0.75, 0.55));
    // A second, much weaker source opposite the key. One light on a sphere
    // leaves half of it a flat silhouette; a fill is what makes the far side
    // read as curved rather than as a hole cut in the page.
    vec3 fill = normalize(vec3(0.62, -0.28, 0.34));

    float lambert = max(dot(n, key), 0.0);
    float wrap = max(dot(n, fill), 0.0) * 0.18;

    // Two specular lobes: a tight one for the wet highlight and a broad one
    // for the sheen across the shoulder. A single lobe reads as plastic.
    float specTight = pow(max(dot(reflect(-key, n), v), 0.0), 78.0) * 0.42;
    float specBroad = pow(max(dot(reflect(-key, n), v), 0.0), 12.0) * 0.09;

    float fres = pow(1.0 - max(dot(n, v), 0.0), 2.6) * u_rim;

    // A HIGHLIGHT GLIDING OVER THE BODY, at rest only.
    //
    // The key and fill are fixed in world space while the SURFACE turns under
    // them, so on a near-smooth resting sphere the shading barely changes and
    // the orb reads as a photograph. A specular whose source orbits the object
    // moves the highlight across the silhouette instead, which is the one cue
    // that says "solid, curved, and switched on". ~20 s per pass: present if
    // you watch it, never a distraction.
    // A BROAD lobe, not a second sun. Measured at exponent 40 it produced a
    // hard white dot that sat beside the key light's own highlight, so the
    // resting orb had two disconnected blobs on it - which reads as a blemish,
    // not as light. Wide and dim is a sheen travelling over a curved surface,
    // which is the thing being described.
    vec3 glideDir = normalize(vec3(cos(t * 0.31), 0.42, sin(t * 0.31)));
    float glide = pow(max(dot(reflect(-glideDir, n), v), 0.0), 16.0) * 0.16 * u_halo;

    // Cheap ambient occlusion: how much of the surface is still surface a short
    // way along the normal. One extra SDF evaluation, and it is what gives the
    // displacement real depth instead of a painted-on look.
    float ao = clamp(orbSDF(p + n * 0.055, t) / 0.055, 0.0, 1.0);
    ao = mix(0.72, 1.0, ao);

    float surf = structureField(rotY(n, t * u_spin), u_structure, t) * u_structureAmount * 0.28;
    // Fine grain, one octave, at four times the displacement frequency. It is
    // shading only - it never moves the surface - so it costs one noise lookup
    // and buys the micro-texture a raymarched sphere otherwise lacks.
    float grain = (vnoise(rotY(n, t * u_spin) * 26.0 + t * 0.12) - 0.5) * 0.05;

    l = u_lum * (0.14 + lambert * 0.72) * ao + wrap + specTight + specBroad + fres * 0.42
        + surf + grain + glide;
    l *= smoothstep(0.0, 0.06, 1.0 - length(uv) * 0.34);
  }

  /*
   * ---- OUTPUT ---------------------------------------------------------------
   *
   * THE HALO IS GONE FROM THE SHADER, deliberately.
   *
   * It used to be exp(-(r - radius) * 6.2) * lum * 0.16, with alpha =
   * max(cov, halo * 5.0). The orb's radius is ~0.92 in a uv space whose
   * shortest half-extent is 1.0, so that exponential was still carrying real
   * alpha at every edge of the canvas — and the colour it carried was vec3(l)
   * with l near zero, i.e. BLACK. On the dark theme that is an invisible glow.
   * On the light theme it is a grey RECTANGLE around the orb, which is exactly
   * the artefact this fixes: a square canvas painted corner to corner.
   *
   * The atmosphere is now a CSS radial-gradient behind the canvas (see orb.tsx),
   * which is circular by construction, cannot leak into a corner, and re-themes
   * with one token. The shader draws the body and nothing else.
   */
  float alpha = clamp(cov, 0.0, 1.0);

  /*
   * Theme. On dark, l IS the ink: light emerging from a near-black page.
   * On light, the same object has to be a DARK body catching light, so the
   * luminance is remapped into a dark band with the shading preserved in the
   * right direction — the lit shoulder stays lighter than the terminator, which
   * a plain 1.0 - l inversion would flip and turn into a photographic
   * negative.
   */
  float ink = mix(mix(0.07, 0.66, clamp(l, 0.0, 1.0)), l, u_dark);

  /*
   * ---- THE RESTING CROWN, COMPOSITED OVER THE BODY --------------------------
   *
   * Two layers, so this is a real over-operator rather than an addition: the
   * body is (ink, alpha) and the crown is (crownInk, crownA), and the canvas is
   * straight-alpha (premultipliedAlpha false, SRC_ALPHA/ONE_MINUS_SRC_ALPHA),
   * so the result has to be un-premultiplied again by outA at the end. Adding
   * the two instead would have made the ring brighten the page wherever it
   * crossed empty space and wash out wherever it crossed the lit shoulder.
   *
   * OCCLUSION. The body is opaque, so a ring point further along the ray than
   * the surface is behind it. pClosest is the marched point of closest
   * approach - the hit point itself when we hit - so it gives a usable body
   * distance on silhouette pixels too, and scaling by (1 - cov) there feathers
   * the ring's disappearance against exactly the same edge the body is
   * antialiased on. A hard step would have left a stair-stepped seam where the
   * ring passes behind the orb.
   */
  float crownA = 0.0;
  if (u_halo > 0.001) {
    float ringDist;
    float ring = ringField(ro, rd, t, ringDist) * u_halo;
    if (ring > 0.0) {
      float bodyDist = length(pClosest - ro);
      float occl = ringDist > bodyDist ? (1.0 - cov) : 1.0;
      crownA = clamp(ring * occl, 0.0, 1.0);
    }
  }
  // Same two-theme rule as the body: light drawn on the near-black page, a dark
  // line on the near-white one. A ring that stayed bright on the light theme
  // would be invisible against the page it is meant to sit on.
  float crownInk = mix(0.12, 0.92, u_dark);

  float outA = crownA + alpha * (1.0 - crownA);
  float outInk = outA > 0.0001
    ? (crownInk * crownA + ink * alpha * (1.0 - crownA)) / outA
    : ink;

  // tramage pour casser le banding sur les degrades sombres
  float dither = (fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453) - 0.5) / 255.0;
  outInk = clamp(outInk + dither, 0.0, 1.0);

  fragColor = vec4(vec3(outInk), outA);
}
`;

const UNIFORM_KEYS = [
  "radius",
  "luminance",
  "noise",
  "frequency",
  "speed",
  "rim",
  "structure",
  "structureAmount",
  "pulse",
  "halo",
] as const;

type UniformKey = (typeof UNIFORM_KEYS)[number];
type Values = Record<UniformKey, number>;

function valuesOf(target: OrbUniformTarget): Values {
  return {
    radius: target.radius,
    luminance: target.luminance,
    noise: target.noise,
    frequency: target.frequency,
    speed: target.speed,
    rim: target.rim,
    structure: target.structure,
    structureAmount: target.structureAmount,
    pulse: target.pulse,
    halo: target.halo,
  };
}

function compile(gl: WebGL2RenderingContext, type: number, src: string) {
  const sh = gl.createShader(type)!;
  gl.shaderSource(sh, src);
  gl.compileShader(sh);
  if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
    const log = gl.getShaderInfoLog(sh);
    gl.deleteShader(sh);
    throw new Error(log ?? "shader compile failed");
  }
  return sh;
}

export type OrbHandle = {
  setState: (state: OrbState) => void;
  setLevel: (level: number) => void;
  /** Freezes/unfreezes shader time without tearing down the GL context. */
  setReducedMotion: (reduced: boolean) => void;
  /** Swaps the lighting model between the two themes, without a context rebuild. */
  setDark: (dark: boolean) => void;
  destroy: () => void;
};

/**
 * A full revolution every ~52 seconds.
 *
 * The resting orb had no rotation at all, which is most of why it read as a
 * still photograph of a lumpy rock. Slow enough that it is never a distraction
 * during a call, fast enough that a few seconds of looking at it shows the
 * surface moving.
 */
const SPIN_RADIANS_PER_SECOND = 0.12;

export function createOrbRenderer(
  canvas: HTMLCanvasElement,
  initial: OrbState,
  initialReducedMotion: boolean,
  initialDark: boolean = true,
): OrbHandle | null {
  let reducedMotion = initialReducedMotion;
  let dark = initialDark;
  const gl = canvas.getContext("webgl2", {
    alpha: true,
    antialias: false,
    premultipliedAlpha: false,
    powerPreference: "low-power",
  });
  if (!gl) return null;

  let program: WebGLProgram;
  try {
    const vs = compile(gl, gl.VERTEX_SHADER, VERT);
    const fs = compile(gl, gl.FRAGMENT_SHADER, FRAG);
    program = gl.createProgram()!;
    gl.attachShader(program, vs);
    gl.attachShader(program, fs);
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
      throw new Error(gl.getProgramInfoLog(program) ?? "link failed");
    }
  } catch {
    return null;
  }

  const buf = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, buf);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const loc = gl.getAttribLocation(program, "a_pos");
  gl.enableVertexAttribArray(loc);
  gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);

  const u = {
    res: gl.getUniformLocation(program, "u_res"),
    time: gl.getUniformLocation(program, "u_time"),
    radius: gl.getUniformLocation(program, "u_radius"),
    lum: gl.getUniformLocation(program, "u_lum"),
    noise: gl.getUniformLocation(program, "u_noise"),
    freq: gl.getUniformLocation(program, "u_freq"),
    speed: gl.getUniformLocation(program, "u_speed"),
    rim: gl.getUniformLocation(program, "u_rim"),
    structure: gl.getUniformLocation(program, "u_structure"),
    structureAmount: gl.getUniformLocation(program, "u_structureAmount"),
    pulse: gl.getUniformLocation(program, "u_pulse"),
    level: gl.getUniformLocation(program, "u_level"),
    dpr: gl.getUniformLocation(program, "u_dpr"),
    dark: gl.getUniformLocation(program, "u_dark"),
    spin: gl.getUniformLocation(program, "u_spin"),
    halo: gl.getUniformLocation(program, "u_halo"),
  };

  const current = valuesOf(ORB_STATES[initial]);
  let target = { ...current };
  let transition = ORB_STATES[initial].transition;
  let level = 0;
  let levelTarget = 0;
  let raf = 0;
  let disposed = false;
  const start = performance.now();
  let last = start;

  // Budget fixe de fragments. Raised from 640x640 to 800x800: the orb is the
  // one hero element in the product and the old ceiling meant a 320px orb on a
  // 1x display was raymarched at 320x320, which is where the soft silhouette
  // and the mushy specular came from.
  const FRAGMENT_BUDGET = 800 * 800;
  /**
   * Supersampling floor.
   *
   * `devicePixelRatio` is the ceiling for TEXT, not for a raymarched signed
   * distance field: the silhouette and the two specular lobes are sub-pixel
   * features, and on a 1x screen they alias badly however good the shader is.
   * Rendering at 1.6x and letting the browser downscale is real anti-aliasing
   * for 2.5x the fragments, which the budget above still bounds.
   */
  const SUPERSAMPLE_FLOOR = 1.6;
  let dpr = 1;

  function effectiveDpr(rect: DOMRect) {
    const device = typeof window === "undefined" ? 1 : window.devicePixelRatio || 1;
    const area = Math.max(rect.width * rect.height, 1);
    const ceiling = Math.max(device, SUPERSAMPLE_FLOOR);
    return Math.max(1, Math.min(ceiling, Math.sqrt(FRAGMENT_BUDGET / area), 3));
  }

  function resize() {
    const rect = canvas.getBoundingClientRect();
    dpr = effectiveDpr(rect);
    const w = Math.max(1, Math.round(rect.width * dpr));
    const h = Math.max(1, Math.round(rect.height * dpr));
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
    gl!.viewport(0, 0, canvas.width, canvas.height);
  }

  function frame(now: number) {
    if (disposed) return;
    const dt = Math.min((now - last) / 1000, 0.05);
    last = now;
    resize();

    const k = 1 - Math.exp((-dt * 1000 * 3) / Math.max(transition, 1));
    for (const key of UNIFORM_KEYS) {
      current[key] += (target[key] - current[key]) * k;
    }
    level += (levelTarget - level) * Math.min(dt * 12, 1);

    const seconds = reducedMotion ? 0 : (now - start) / 1000;
    /*
     * THE BREATH, applied on the CPU.
     *
     * A slow swell in the radius, ~11 s a cycle, scaled by the crown's presence
     * so it exists at rest and nowhere else. It lives here rather than in
     * orbSDF because the value is constant across the whole frame: computing it
     * inside the distance function would evaluate the same sine up to 96 times
     * per pixel for the march and six more for the normal, to produce the
     * number this one line already has. Reduced motion freezes `seconds` at 0,
     * so sin(0) leaves the radius exactly where the state put it.
     */
    const breath = current.halo * Math.sin(seconds * 0.55) * 0.013;

    gl!.useProgram(program);
    gl!.uniform2f(u.res, canvas.width, canvas.height);
    gl!.uniform1f(u.time, seconds);
    gl!.uniform1f(u.radius, current.radius + breath);
    gl!.uniform1f(u.lum, current.luminance);
    gl!.uniform1f(u.noise, current.noise);
    gl!.uniform1f(u.freq, current.frequency);
    gl!.uniform1f(u.speed, current.speed);
    gl!.uniform1f(u.rim, current.rim);
    gl!.uniform1f(u.structure, current.structure);
    gl!.uniform1f(u.structureAmount, current.structureAmount);
    gl!.uniform1f(u.pulse, current.pulse);
    gl!.uniform1f(u.level, level);
    gl!.uniform1f(u.dpr, dpr);
    gl!.uniform1f(u.dark, dark ? 1 : 0);
    // Reduced motion freezes shader time, so the spin stops with everything
    // else rather than needing its own guard.
    gl!.uniform1f(u.spin, SPIN_RADIANS_PER_SECOND);
    gl!.uniform1f(u.halo, current.halo);

    gl!.clearColor(0, 0, 0, 0);
    gl!.clear(gl!.COLOR_BUFFER_BIT);
    gl!.enable(gl!.BLEND);
    gl!.blendFunc(gl!.SRC_ALPHA, gl!.ONE_MINUS_SRC_ALPHA);
    gl!.drawArrays(gl!.TRIANGLES, 0, 3);

    raf = requestAnimationFrame(frame);
  }

  raf = requestAnimationFrame(frame);

  return {
    setState(state: OrbState) {
      const next = ORB_STATES[state];
      target = valuesOf(next);
      transition = next.transition;
    },
    setLevel(v: number) {
      levelTarget = Math.max(0, Math.min(1, v));
    },
    setReducedMotion(reduced: boolean) {
      reducedMotion = reduced;
    },
    setDark(next: boolean) {
      dark = next;
    },
    destroy() {
      disposed = true;
      cancelAnimationFrame(raf);
      gl.deleteBuffer(buf);
      gl.deleteProgram(program);
    },
  };
}
