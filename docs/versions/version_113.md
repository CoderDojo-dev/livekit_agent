# Version 113 — Billing disputes, cross-call caller memory, real line diagnostics

> **Base branch:** `version_112` (`968b269`, pushed state)
> **Commits:** 2 — disputes + memory + diagnostics `362aca7`, version doc
> **New containers:** None
> **livekit-agents SDK:** 1.6.5 (no bump)
> **Migration:** **4 NEW** — `0022_billing_disputes_installments`, `0023_line_activation`, `0024_backfill_installments` (head moves to `0025_caller_memory`)
> **Rebuild:** business-api, context-service, decision-service, execution-service, notification-service, policy-service, provisioning-sim, agent-worker, both web bundles; **alembic upgrade required**

---

## Containers & SDK

| Item                  | Change                                                        |
|-----------------------|---------------------------------------------------------------|
| New containers        | None                                                          |
| livekit-agents SDK    | `1.6.5` (unchanged)                                           |
| Migrations            | `0022_billing_disputes_installments` (disputes + installments), `0023_line_activation`, `0024_backfill_installments`, `0025_caller_memory` (watermark-based forgetting) |
| Backend               | business-api (`disputes.py` new), context-service (`caller_memory.py`, `billing_analysis.py`, `billing_repository.py`, `line_diagnostics.py` new), policy-service (`rules/dispute.py` new), decision-service scorer, execution-service executor/projections, notification-service templates, provisioning-sim, agent-worker (memory_brief, diagnosis, confirmations tools; all agents' instructions) |
| Frontend builds       | admin_dashboard: `/disputes` console route + dispute-view (+tests); customer_portal: billing/preferences surfaces, memory.server.ts, translations |
| alembic head          | **`0025_caller_memory`** (was `0021_ticket_updated_at`)       |

---

## What's New in This Branch

### Billing disputes — operator side (UC-FAC-06 / UC-FAC-07) (`362aca7`)

- The customer half existed: the agent can open a claim and the portal shows it with reason, contested amount and deadline. Without this module none of that could ever be **answered** — a claim would sit in a table nobody could work.
- `business-api/disputes.py` (new): opening a claim marks the invoice `disputed`, which deliberately pulls it out of the FIFO settlement in the execution projection — money arriving must not quietly pay down the very invoice being contested. Closing restores the invoice to the status it actually held (`invoice_prior_status` stored at open time, not guessed at close).
- Admin console: `/disputes` route, `dispute-view.ts` (+tests), `disputes.server.ts`. Policy-service: `rules/dispute.py`.

### Cross-call caller memory (`362aca7`)

- **The gap:** `SessionUserData` is per-call. Nothing read a caller's previous `conversation.call_sessions`/`turns`, so someone who rang yesterday about a disputed invoice began again from zero today: same identity check, same explanation, same "which invoice was it?" The rows to do better have existed since 0003.
- `context-service/caller_memory.py` + migration `0025`: a brief assembled from structured rows — call count, last disposition, open tickets — FACTS, not an LLM summary. Injected by the agent's `memory_brief`.
- **Why a watermark and not a delete:** the obvious design is a "forget me" button deleting history; it cannot be built here (audit ledger + shared tables), so forgetting is watermark-based.

### Real line diagnostics (UC-SUP-01 / UC-SUP-04) (`362aca7`)

- `diagnose_data_issue` was a facade — its own docstring admitted it; "my internet does not work" produced a ticket every time. `line_diagnostics.py` explains the large fraction the platform could already answer: exhausted data bundle, blocked line, SIM replacement still in the post, roaming off abroad. Backed by `0023_line_activation`.

### Also

- Installments on invoices (`0022` + backfill `0024`), `billing_analysis.py`/`billing_repository.py`, `seed_billing_history.py`.
- Agent-worker: `confirmations.py` tool, persona/instruction updates across billing/technical/triage/account agents; decision scorer, execution projections, notification template parity tests.

---

## Validation

- `scripts/test_committed.ps1 -Ref version_113` → **GREEN, exit 0** — 215 + 202 + 48 + 38 = **503 passed** (+105 vs v112), 0 failed.
- Version_112 on remotes untouched (`968b269`).