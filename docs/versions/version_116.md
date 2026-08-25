# Version 116 — Reliability pass: MCP timeouts, notification outcome reconcile, STT query repair

> **Base branch:** `version_115` (`06ec7c8`, pushed state)
> **Commits:** 2 — reliability pass `5cab742`, version doc
> **New containers:** None
> **livekit-agents SDK:** 1.6.5 (no bump)
> **Migration:** **NEW `0026_notification_provider_reference`** (head moves to `0026`)
> **Rebuild:** agent-worker, ticketing-glpi MCP, knowledge-service, notification-service, business-api; customer_portal web bundle; alembic upgrade

---

## Containers & SDK

| Item                  | Change                                                        |
|-----------------------|---------------------------------------------------------------|
| New containers        | None                                                          |
| livekit-agents SDK    | `1.6.5` (unchanged)                                           |
| Migration             | `0026_notification_provider_reference` — store the provider's message id so a queued notification can be resolved to its real outcome |
| Backend               | agent-worker (`mcp_clients/_timeouts.py` new, toolsets, tts lifecycle, voice_flow, routing/escalation/ticket tools), ticketing-glpi (client/mirror/server/ticket ops + reconciliation tests), knowledge-service (`query_repair.py` new), notification-service (`reconcile.py` new + channels/main/service) |
| Frontend builds       | customer_portal: route-boundaries.tsx, optimize-deps.ts/.test.ts (vite optimizeDeps list); admin notifications route |
| alembic head          | **`0026_notification_provider_reference`**                    |

---

## What's New in This Branch

### MCP client timeout policy in one place (`5cab742`)

- `MCPServerHTTP` defaults `client_session_timeout_seconds` to 5 and ENFORCES it (`anyio.fail_after` → `McpError(REQUEST_TIMEOUT)`). A toolset that passes nothing inherits a 5-second ceiling regardless of how long the server behind it can legitimately take — when the ceiling is lower than the server's own budget, the agent gives up on a request the server is still executing.
- `_timeouts.py` centralises per-toolset budgets; tests incl. the ticketing deadline.

### Notification outcomes, not just intent (`5cab742`)

- Twilio answers create with 201 / status "queued": ACCEPTANCE, not delivery — decided seconds later, asynchronously. A log built only from send-time info records intent; on 23 Aug it recorded a WhatsApp as delivered while Twilio's own log had it failed with error 63015 (recipient not joined to the sandbox).
- Migration `0026` stores the provider message id; `reconcile.py` resolves queued notifications to provider truth; failure reasons surfaced (+tests, parity checks, `scripts/check_notifications.py`).

### Repair what STT mangles before retrieval (`5cab742`)

- The query reaching retrieval is what the recogniser heard, not what the caller said: "4G" → "quatre g", "roaming" → "rooming", "USSD" → "u s s d". The corpus is indexed on correct spellings, so a single mangled content word removes the anchor both dense embedding and BM25 depend on — the caller heard "je n'ai pas cette information" about something the platform knows. `query_repair.py` fixes domain vocabulary pre-retrieval (+tests).

### Also

- TTS lifecycle test; knowledge toolset consolidation (`ticketing_toolset.py` removed); portal `route-boundaries.tsx` + `optimize-deps.ts` fixing vite's `optimizeDeps.include` ("Cannot read properties of null (reading 'useContext')").

---

## Validation

- `scripts/test_committed.ps1 -Ref version_116` → **GREEN, exit 0** — 217 + 226 + 69 + 38 = **550 passed** (+45 vs v115), 0 failed.
- Version_115 on remotes untouched (`06ec7c8`).