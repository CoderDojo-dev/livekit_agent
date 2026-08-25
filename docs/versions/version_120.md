# Version 120 — Auth experience rebuilt: shared auth shell, sliding tabs, constellation backdrop

> **Base branch:** `version_119` (`8bb19ff`, pushed state)
> **Commits:** 2 — auth rebuild `6b02104`, version doc
> **New containers:** None
> **livekit-agents SDK:** 1.6.5 (no bump)
> **Migration:** none (head stays `0026_notification_provider_reference`)
> **Rebuild:** BOTH web bundles — **new dependencies**: `@designcodeio/threeui ^1.1.0` + `three ^0.185.1`

---

## Containers & SDK

| Item                  | Change                                                        |
|-----------------------|---------------------------------------------------------------|
| New containers        | None                                                          |
| livekit-agents SDK    | `1.6.5` (unchanged)                                           |
| Frontend builds       | admin_dashboard + customer_portal: package.json gains **@designcodeio/threeui ^1.1.0**, **three ^0.185.1**; new components auth-shell / auth-backdrop x2, slide-tabs (+tests); login/signup rebuilt; optimize-deps lists extended |
| alembic head          | `0026_notification_provider_reference` (unchanged)            |

---

## What's New in This Branch

### Auth screens as one shared experience (`6b02104`)

- `auth-shell.tsx` — the frame `/login` and `/signup` share: **constellation backdrop behind, one card in front** (ported to both frontends).
- `slide-tabs.tsx` — a two-option switch whose selection slides, and a panel that slides with it. The portal's `<Segmented>` primitive swaps pressed colours instantly — right for a filter above a table but it says nothing about direction. Here the two options are two DIFFERENT FORMS, and the movement IS the explanation.
- `auth-backdrop.tsx` on both apps; login routes rebuilt on both consoles.

### Dependency bump

- `@designcodeio/threeui ^1.1.0`, `three ^0.185.1` (both frontends); optimize-deps vite lists extended accordingly (same single-list pattern with tests).

---

## Validation

- `scripts/test_committed.ps1 -Ref version_120` → **GREEN, exit 0** — 239 + 260 + 88 + 38 = **625 passed**, 0 failed.
- Version_119 on remotes untouched (`8bb19ff`).