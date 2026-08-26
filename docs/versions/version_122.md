# Version 122 — Fixed opening line, knowledge-search time budget, shared constellation layer

> **Base branch:** `version_121` (`3f4fc52`, pushed state)
> **Commits:** 2 — greeting + budget + constellation `46db7ee`, version doc
> **New containers:** None
> **livekit-agents SDK:** 1.6.5 (no bump)
> **Migration:** none (head stays `0027_agent_tool_invocations`)
> **Rebuild:** agent-worker, ai-knowledge-rag MCP, knowledge-service, customer_portal + admin_dashboard bundles

---

## Containers & SDK

| Item                  | Change                                                        |
|-----------------------|---------------------------------------------------------------|
| New containers        | None                                                          |
| livekit-agents SDK    | `1.6.5` (unchanged)                                           |
| Backend               | agent-worker: `agents/greeting.py` (new), server.py, triage_agent, Dockerfile; ai-knowledge-rag: knowledge_search budget + `tests/` (new); knowledge-service: main.py (+170), Dockerfile |
| Frontend builds       | customer_portal: `constellation-layer.tsx` (new), orb-config (+tests)/orb-renderer, assistant route, live-stream, scene/auth backdrops, copy fr, styles; admin_dashboard: transcript (+tests) |
| alembic head          | `0027_agent_tool_invocations` (unchanged)                     |

---

## What's New in This Branch

### The opening line is fixed text now, not a generated one (`46db7ee`)

Measured on a real portal call, from the worker log:

```
09:00:22.067  Triage session started
09:00:25.642  LLM metrics   ttft=3.48s  prompt=2536  cached=0
09:00:26.287  TTS metrics   ttfb=0.25s
```

The caller heard the first syllable **~4.2 s after the session was up** — and every millisecond of it was spent generating "hello". `greeting.py` serves the opening line as fixed text per language; `test_opening_line.py` covers it.

### Knowledge search has a time budget (`46db7ee`)

- A voice caller is waiting: **a slow answer is a failed answer.** Retrieval is ~0.7 s warm (dense + BM25 is ~6 ms; the cross-encoder relevance gate is essentially all the rest).
- The budget is the TOTAL for the whole tool call, both attempts included, and it must stay **BELOW** the ceiling the agent puts on the MCP request (`KNOWLEDGE_MCP_TIMEOUT_S`, 9 s — see `_timeouts.py`, v116). If it ever exceeded that ceiling the agent would abandon a search this server was still running, and the retry would never get the chance to help.
- `tests/test_knowledge_search_resilience.py` (new).

### One constellation, two placements (`46db7ee`)

- `constellation-layer.tsx` — the drifting line-network, lazily loaded, filling whatever box it is put in. It sits behind the auth screens AND behind the assistant's orb; those need different POSITIONING (auth fixed to the viewport, assistant absolute inside `<main>`) but the field itself is one copy.
- Orb config/renderer tuning (+`orb-config.test.ts`), assistant route, live-stream, styles.

---

## Validation

- `scripts/test_committed.ps1 -Ref version_122` → **GREEN, exit 0** — 239 + 287 + 88 + 38 = **652 passed** (+18 vs v121), 0 failed.
- Version_121 on remotes untouched (`3f4fc52`).