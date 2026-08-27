# Version 123 — Background-animation preference, orb surface rework

> **Base branch:** `version_122` (`fb0baaa`, pushed state)
> **Commits:** 2 — preference + orb `25cff58`, version doc
> **New containers:** None
> **livekit-agents SDK:** 1.6.5 (no bump)
> **Migration:** none (head stays `0027_agent_tool_invocations`)
> **Rebuild:** customer_portal web bundle only. **Backend untouched.**

---

## Containers & SDK

| Item                  | Change                                                        |
|-----------------------|---------------------------------------------------------------|
| New containers        | None                                                          |
| livekit-agents SDK    | `1.6.5` (unchanged)                                           |
| Backend service code  | none (frontend-only version)                                  |
| Frontend builds       | customer_portal: 15 files changed +426/−312 (preferences store + screen, orb config/renderer/component, live-stream, scene-backdrop, data, primitives, copy fr, styles) |
| alembic head          | `0027_agent_tool_invocations` (unchanged)                     |

---

## What's New in This Branch

### `backgroundAnimation` preference (`25cff58`)

- Controls the drifting constellation field behind the orb on `/assistant`. Off paints that screen flat black instead.
- **Deliberately SEPARATE from `reduceMotion`:** reduce-motion is an accessibility answer and blunt by design — it stills the whole portal and the system setting overrides it. This is a taste answer for one decoration on one screen, chosen by people who want the rest of the portal to keep moving. Folding the two together would mean the only way to get a quiet assistant backdrop is to flatten every other screen too.
- Wired through the preferences store (+tests) and the preferences screen.

### Orb surface rework (`25cff58`)

- Two earlier attempts at giving the orb a readable surface were rejected and are documented as such: hairline rings in ORBIT around the body read as *an element beside the orb*, not the orb itself; blending it towards a flat disc lost the body. The current pass reworks the surface in `orb-config.ts` / `orb-renderer.ts` / `orb.tsx` (+tests).
- `live-stream`, `scene-backdrop`, `data`, `primitives`, French copy and styles follow.

---

## Validation

- `scripts/test_committed.ps1 -Ref version_123` → **GREEN, exit 0** — 239 + 287 + 88 + 38 = **652 passed**, 0 failed.
- Version_122 on remotes untouched (`fb0baaa`).