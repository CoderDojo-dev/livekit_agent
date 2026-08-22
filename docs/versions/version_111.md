# Version 111 — Assistant scene: light-mode orb fix, centred summary, richer call bar, calmer prompts

> **Base branch:** `version_110`
> **New containers:** None · **SDK:** 1.6.5 (no bump) · **Migration:** none (head stays `0021_ticket_updated_at`)
> **Rebuild:** customer_portal web bundle only. **Backend untouched.**

---

## 1. The light-mode square around the orb — a real shader bug

The orb's atmosphere was computed in the fragment shader and folded into the output alpha:

```glsl
float halo  = exp(-max(length(uv) - u_radius, 0.0) * 6.2) * u_lum * 0.16;
float alpha = clamp(max(cov, halo * 5.0), 0.0, 1.0);
fragColor   = vec4(vec3(l), alpha);
```

The orb's radius is ~0.92 in a uv space whose shortest half-extent is 1.0, so that exponential was
**still carrying real alpha at every edge of a square canvas** — and the ink it carried was
`vec3(l)` with `l` near zero, i.e. black. Measured at the `listening` state:

| point on the canvas | alpha | ink   | painted onto a #fdfdfd page |
| ------------------- | ----: | ----: | --------------------------- |
| edge midpoint       | 0.469 | 0.094 | **57% grey**                |
| corner              | 0.036 | 0.007 | 96% grey                    |

On the near-black page that is an invisible glow. On the light page it is the grey rectangle in the
screenshot. It was never a CSS box — it was the orb painting its own canvas corner to corner.

**Two fixes.** The shader now outputs `alpha = cov` and nothing else, so a pixel outside the body is
fully transparent by construction. The atmosphere moved to a CSS radial-gradient behind the canvas
(`orb.tsx`), which is circular by construction, cannot reach a corner, and re-themes in one branch.

**And the orb is now theme-aware at all**, which it never was. It rendered white-on-black in both
themes. A lit object cannot be theme-agnostic, so a `u_dark` uniform now remaps the luminance into a
dark band on the light theme — `mix(0.07, 0.66, l)` — which keeps the lit shoulder lighter than the
terminator. A plain `1.0 - l` inversion would flip the shading and produce a photographic negative.
The CSS fallback (no WebGL2) follows the same rule.

## 2. The resting orb — "boring", and it was

Five changes, all aimed at the same thing: a resting object should look *finished*.

| | before | after | why |
|---|---|---|---|
| `noise` | 0.045 | 0.022 | a few big soft lumps is what made it a potato |
| `frequency` | 1.6 | 3.6 | shallower **and** finer reads as polished stone |
| `luminance` | 0.34 | 0.54 | at 0.34 it read as switched off under "Ready when you are" |
| `rim` | 0.5 | 0.9 | a real lit edge, so the silhouette separates from the page |
| `radius` | 0.82 | 0.88 | presence, with room left for the CSS atmosphere |

Plus, in the renderer:

- **Slow axial spin** (`u_spin`, ~52 s per revolution) applied to the *sample point*, so the
  displacement and structure fields turn together and it reads as one solid body rotating rather
  than a pattern sliding over a sphere. It was completely static before — most of why it looked
  like a photograph of a rock.
- **Cheap ambient occlusion** — one extra SDF evaluation a short way along the normal. This is what
  gives the displacement real depth instead of a painted-on look.
- **A fill light** opposite the key. One light on a sphere leaves half of it a flat silhouette.
- **Two specular lobes** (tight + broad) instead of one. A single lobe reads as plastic.
- **Supersampling floor of 1.6×.** `devicePixelRatio` is the right ceiling for text, not for a
  raymarched SDF: the silhouette and the speculars are sub-pixel features, so on a 1× display the
  orb was raymarched at 320×320. Fragment budget raised 640² → 800² to bound it.

## 3. The call summary is now a dialog

It was a card wedged under the stage, competing with the orb for the middle of the screen and
missable entirely on a short viewport. New `Modal` primitive in `data.tsx` — centred, `backdrop-blur`
over the scene, X in the trailing top corner, Escape to close, focus moved to the close control and
returned to the opener, Tab cycling trapped inside.

Blur rather than a heavier scrim: at 60% black alone the page behind stayed perfectly readable and
the eye kept going back to it.

It is a sibling of `Panel`, not a replacement: a Panel is a side sheet for inspecting one row while
its list stays visible; a Modal is for an event with nothing behind it that matters.

## 4. "Checking this for you…" was at the top

`<WorkingIndicator>` was rendered *before* the message list. The list is sorted oldest-first and the
depth shading keeps the last item at full opacity — so the newest thing was at the bottom and the
"still working" notice was at the top, sitting on the oldest, most faded turn. Moved below the list,
and its exit now recedes downward instead of drifting up across the message above it.

## 5. Prompt chips — slower, and no longer a rota

The old behaviour was one interval advancing one slot at a time, round-robin: exactly one
transition, every 2.6 s, forever, in the same order. Metronomic motion in the corner of the eye is
the kind a reader starts predicting.

Each slot now runs its **own** `setTimeout`, re-armed with a **new random dwell** every cycle
(5.2–11.8 s), and the fade is slowed from 0.42 s to **0.9 s in both directions** (`mode="wait"` per
slot means the outgoing chip completes its fade *out* before the incoming one begins its fade *in* —
a chip never simply disappears).

Simulated over 4,000 × 10-minute runs:

| chips mid-transition at a random instant | share |
| ---------------------------------------- | ----: |
| none — nothing moving                    | 39.1% |
| one                                      | 41.1% |
| two                                      | 16.6% |
| three or four                            |  3.2% |

Two or more overlap in **100%** of runs. The old rota could produce only the "exactly one" column.

## 6. The grid is full-screen now

The field was `absolute inset-0` *inside the route*, so it stopped at the main element's padding and
again at the rail — a rectangle of texture laid on the page rather than the page itself. It is
portalled into `document.body` and `fixed`.

`fixed` alone would not have worked: the route sits inside `<TabPanel>`, which animates `y` and
therefore leaves a transform on an ancestor, and a transformed ancestor turns `fixed` back into
`absolute`. A portal is the only placement immune to that.

**It paints at `z-index: -1`, and that number is load-bearing.** Appending to `<body>` puts it last
in document order, and the shell's subtree sits in the same z-0 painting group (TabPanel's transform
forms a stacking context painted in exactly that group), so a tie is broken by document order and
the backdrop would have covered the orb, the copy and the controls. The stage's own `z-10` cannot
help — that z-index is scoped *inside* the route's stacking context.

This was caught by testing the paint order in the browser rather than by reading the spec:

```
z-index  0 → [backdrop, stage, shell]   ← backdrop on top: assistant screen blank
z-index -1 → [stage, shell, backdrop]   ← correct
```

The mask also changed job: it was a 72%×62% spotlight, right when the layer was a rectangle hiding
its own edges, but full-screen that reads as a bright patch behind the orb with the rest of the room
unlit. It is a 118%×108% vignette now — full strength across the middle two thirds, softening only
at the frame. The corner brackets were removed with it: they drew the edges of a box that no longer
exists, and three of the four would have ended up behind the rail and the top bar.

## 7. Call-bar controls

Two controls (microphone, End) left the two most common mid-call needs unanswered. Four now, End in
the middle, inputs on one side and outputs on the other:

```
[ mic ]  [ captions ]   End   [ speaker ]
```

**Every one is real.** Captions write the same preference the Preferences screen owns and which
`LiveStream` already reads. The speaker drives `RoomAudioRenderer`'s `muted` prop — which has always
been accepted and was simply pinned to `false`, so there was no way to silence the assistant short
of ending the call. Mic and speaker are independent on purpose: muting your speaker while you keep
talking is ordinary in a room with other people in it. Each toggle carries `aria-pressed` and an
active surface so its state is visible, not just audible.

### What I did NOT add, and why

The reference layout has a **keyboard/text** button. The agent-worker has no text-input path — no
`lk.chat` handler, no text-enabled room input, verified by grep across `apps/agent-worker` — so that
button would open a box that sends into nothing. A control that looks like a feature and is not is
worse than a missing one. It needs an agent-side change first; say the word and I will do that
instead.

---

## Validation

- `npx tsc --noEmit` → clean. `npx eslint src` → **0 errors**, 1 pre-existing warning.
- `npx vitest run` → **10 files, 93 tests passing**. `npm run build` → exit 0.
- **Shader compiles and links** in a real WebGL2 context after every edit (`createOrbRenderer`
  returns non-null; it returns null on compile or link failure). `setDark`, `setState` and
  `setLevel` all exercised without throwing.
- Template-literal integrity checked: the GLSL comments originally contained backticks, which closed
  the JS template and produced seven parse errors. Now asserted — exactly one backtick between the
  opening delimiter and the next declaration, and zero live `halo` references in shader code.
- Grid mask confirmed compiled as the wide vignette (`radial-gradient(118% 108% …)`).
- Paint-order fix confirmed empirically in the browser (table above).
- Prompt timing distribution simulated over 4,000 runs (table above).

**Not verified:** the orb's actual rendered pixels. `requestAnimationFrame` does not fire in this
environment — the browser pane does not composite — so `readPixels` returns a cleared buffer and
screenshots time out. The alpha fix is proven by source (`alpha = clamp(cov, 0.0, 1.0)`, with the
corner's `cov = 0`) and by the arithmetic above, but **the light-mode orb wants a human eye on it.**

---

## Addendum — the field was off-centre, and everything was still too quick

Two follow-ups after the first pass landed.

### The 128px shift, and chips under the rail

Portalling the backdrop into `<body>` fixed the padding gap but introduced a worse fault: `<body>`
is the **viewport**, and the content area is 256px narrower than it whenever the rail is open. So
the aurora and the scan centred on the wrong box, and the prompt chips on the leading side landed
underneath the rail.

Reproduced at 1440×800, rail 256px, top bar 64px:

| | layer centre X | offset from the orb | leading chip X | under the 256px rail? |
| --- | ---: | ---: | ---: | --- |
| portalled to `<body>` | 720 | **−128px** | 43 | **yes** |
| portalled to `<main>` | 848 | **0** | 292 | no |

−128px is exactly half the rail width, which is the signature of centring on the viewport instead
of the content area.

`<main>` **is** the content area, so `absolute inset-0` against it is right by construction rather
than by arithmetic — it re-centres itself when the rail collapses, and `<main>`'s own
`overflow-hidden` clips it for free. `<main>` now carries `relative isolate` and publishes itself
through a small `SceneRootProvider`, so the backdrop portals into a real node rather than guessing
at one. The `z-index: -1` reasoning is unchanged and still load-bearing; `isolate` is what keeps
that negative layer contained inside `<main>` instead of escaping under the page.

### Slower, in every layer

| | before | after | |
| --- | ---: | ---: | --- |
| chip fade (each direction) | 0.9s | **1.5s** | a transition fast enough to read as an *event* takes attention a backdrop must not take |
| chip dwell | 5.2–11.8s | **7–15s** | a 3.0s swap inside a 5.2s dwell left a slot animating more often than it was still |
| scan line | 11s | **19s** | it crossed fast enough that the eye followed it rather than noticing it once |
| scan ramps | 14% of cycle | **26%** | it snapped on and off at the edges instead of arriving and leaving; it now rests at zero between passes |
| grid drift | 24s | **36s** | the field has to be the calmest layer, slower than the pass that crosses it |

Resulting cadence, simulated over 3,000 × 10-minute runs: **5.4 swaps per slot per minute**, with
nothing moving 28.8% of the time, one chip 41.6%, and two or more 29.6%.

Verified in the browser: `portal-scan` 19s, `portal-grid-drift` 36s, `portal-aurora` 20s,
`portal-float` 7s. Gate re-run — tsc clean, eslint 0 errors, 93 tests, build exit 0.
