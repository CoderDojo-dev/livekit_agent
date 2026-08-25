# Version 119 — Self-service onboarding (no-line signup), signup rebuild, agent personas rework

> **Base branch:** `version_118` (`7538a14`, pushed state)
> **Commits:** 2 — onboarding + signup + personas `8f0ca33`, version doc
> **New containers:** None
> **livekit-agents SDK:** 1.6.5 (no bump)
> **Migration:** none (head stays `0026_notification_provider_reference`)
> **Rebuild:** business-api (onboarding module), agent-worker, both web bundles

---

## Containers & SDK

| Item                  | Change                                                        |
|-----------------------|---------------------------------------------------------------|
| New containers        | None                                                          |
| livekit-agents SDK    | `1.6.5` (unchanged)                                           |
| Backend               | business-api: `onboarding.py` (new), main.py wiring; agent-worker: all six agents + language_policy `spoken_line` helper, clarification/escalation/session-flow tools; seed_extra_customers updated |
| Frontend builds       | customer_portal: signup.tsx rebuilt (+306/−93), register.tsx redirect (new); admin_dashboard: 19 api server fns hardened, own optimize-deps list, route-progress/motion-tokens |
| alembic head          | `0026_notification_provider_reference` (unchanged)            |

---

## What's New in This Branch

### Self-service subscription for people with no line at all (`8f0ca33`)

- **The gap:** `portal_auth.signup_client` CLAIMS a login for a line that already exists and deliberately creates no telecom data. The other half did not exist: somebody with NO line at all could not become a customer through the portal.
- `onboarding.py` creates the line and asks for only the four things a person actually knows about themselves — name, CIN, phone to reach them on, where they live. Everything else an account needs (MSISDN, plan, starting balance, identity verifier) is **derived**, because a person signing up cannot choose an offer before they have an account, nor invent a balance.
- Tests: `test_onboarding.py`, `test_admin_covers_advisor.py`.

### Signup rebuilt; /register is a redirect (`8f0ca33`)

- Both ways into an account live on `/signup`, which carries the one form and the choice between them (+306/−93). `/register` stays as a pure redirect: it is not a page, it is a URL people guess — the guessable URL and the old login-screen link still land somewhere without a second form drifting out of step.

### Agents & console polish (`8f0ca33`)

- All six agents' personas/instructions reworked; `spoken_line()` picks the right table per language; new `tests/language/`.
- Admin: every api server fn hardened; own `optimize-deps` list (same null-useContext fix pattern as the portal).

---

## Validation

- `scripts/test_committed.ps1 -Ref version_119` → **GREEN, exit 0** — 239 + 260 + 88 + 38 = **625 passed** (+43 vs v118), 0 failed.
- Version_118 on remotes untouched (`7538a14`).