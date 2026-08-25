# Version 118 — Clarification ladder strategy change, agent readiness probe, real MCP /health

> **Base branch:** `version_117` (`77b8b1a`, pushed state)
> **Commits:** 2 — ladder + readiness + health `a1422a4`, version doc
> **New containers:** None
> **livekit-agents SDK:** 1.6.5 (no bump)
> **Migration:** none (head stays `0026_notification_provider_reference`)
> **Rebuild:** agent-worker, ai-knowledge-rag + messaging-gateway MCP servers, compose apps

---

## Containers & SDK

| Item                  | Change                                                        |
|-----------------------|---------------------------------------------------------------|
| New containers        | None                                                          |
| livekit-agents SDK    | `1.6.5` (unchanged)                                           |
| Backend               | agent-worker (clarification_tools ladder, instruction_kit, Dockerfile), MCP servers serve real /health, health_check.py upgraded |
| Tooling               | `scripts/agent_readiness.py` (new)                            |
| alembic head          | `0026_notification_provider_reference` (unchanged)            |

---

## What's New in This Branch

### Clarification ladder: change STRATEGY before reaching for a human (`a1422a4`)

- Three failed clarifications usually means the QUESTION failed, not the caller. On a phone line the words arrive through a speech recogniser — the common cause is a mis-transcribed place name, reference or number. Offering a manager for that escalates a caller who never needed one, over a problem a closed question or a spelled-out reference would have solved.
- Attempt 3 tries a different approach; the human offer comes one attempt later if that also fails. The two thresholds are deliberately separate numbers.
- `tests/clarification/test_clarification_ladder.py` (new).

### Agent readiness (`a1422a4`)

- `scripts/agent_readiness.py` answers: is the agent fit to take a LIVE call right now? Persona-contract checks prove a persona's prompt only names tools it owns — that is half the contract. The other half: can those tools actually do anything? A self-consistent persona holding a tool whose service is down makes the caller hear a promise and then a failure. This walks from each persona's registered tools out to their services.

### Real /health on the MCP servers (`a1422a4`)

- The three MCP servers all serve /health now. They were TCP-only because two of them did not — and a listening socket is not a working service: a process wedged after startup accepts the connection and answers nothing. Nothing left that can only be checked by opening a socket.

---

## Validation

- `scripts/test_committed.ps1 -Ref version_118` → **GREEN, exit 0** — 217 + 239 + 88 + 38 = **582 passed** (+8 vs v117), 0 failed.
- Version_117 on remotes untouched (`77b8b1a`).