# Version 121 — Tool-call telemetry per persona (migration 0027), agent tool matrix & trend chart

> **Base branch:** `version_120` (`efa0d08`, pushed state)
> **Commits:** 2 — tool telemetry `065b372`, version doc
> **New containers:** None
> **livekit-agents SDK:** 1.6.5 (no bump)
> **Migration:** **NEW `0027_agent_tool_invocations`** (head moves to `0027`)
> **Rebuild:** agent-worker (telemetry hook), business-api (read paths), admin_dashboard web bundle; **alembic upgrade required**

---

## Containers & SDK

| Item                  | Change                                                        |
|-----------------------|---------------------------------------------------------------|
| New containers        | None                                                          |
| livekit-agents SDK    | `1.6.5` (unchanged)                                           |
| Migration             | `0027_agent_tool_invocations` — records which tool each persona called and whether it worked |
| Backend               | agent-worker: `observability/metrics_hook.py` (`function_tools_executed` handler), `conversation/writer.py`; business-api: main.py + repositories.py read paths; persistence: `models/conversation.py` (+51) |
| Frontend builds       | admin_dashboard: `agent-tool-matrix.tsx` (+tests), `agent-trend-chart.tsx` (new), agents route rebuilt, i18n/query-keys/primitives |
| alembic head          | **`0027_agent_tool_invocations`**                              |

---

## What's New in This Branch

### Tool-call telemetry per persona (`065b372`)

- **The gap:** the console could say how many calls a persona handled and how many tokens it spent — and nothing at all about what it DID. "Which tools does the billing agent actually reach for?" and "is the ticketing tool failing?" had no answer anywhere, not even an approximate one.
- **Why none of the three candidate sources works:**
  - `execution.action_ledger` records WRITE actions only (six types), carries no persona column, and — measured on the current database — none of its 18 rows join to `conversation.call_sessions`. It cannot attribute anything.
  - The Prometheus `actions` counter has no agent label and expires with the scrape retention window: it answers "how many today", never "which agent, over the last month".
  - `conversation.turns.detected_intent` is what the caller WANTED, not what the agent ran.
- **Captured at the one place that knows it:** the worker's `function_tools_executed` handler — the SDK fires it once per batch of tool calls with the calls and their outputs zipped together, while the session still holds the agent that was speaking. Downstream nothing does.
- Migration `0027` + `seed_tool_invocations.py` + `test_tool_call_telemetry.py`.

### Console surfaces (`065b372`)

- `agent-tool-matrix.tsx` (+tests) — which persona reaches for which tool, and the failure rate.
- `agent-trend-chart.tsx` — per-agent trend over time.
- `/agents` route rebuilt; auth-backdrop polish on both frontends.

---

## Validation

- `scripts/test_committed.ps1 -Ref version_121` → **GREEN, exit 0** — 239 + 269 + 88 + 38 = **634 passed** (+9 vs v120), 0 failed.
- Version_120 on remotes untouched (`efa0d08`).