# Version 115 — Agent-worker metrics, generated Grafana dashboards, metrics_check

> **Base branch:** `version_114` (`ff99b14`, pushed state)
> **Commits:** 2 — worker metrics + dashboards `1d43753`, version doc
> **New containers:** None (uses the v114 prometheus/grafana tier)
> **livekit-agents SDK:** 1.6.5 (no bump)
> **Migration:** none (head stays `0025_caller_memory`)
> **Rebuild:** agent-worker (metrics port), both web bundles (favicons)

---

## Containers & SDK

| Item                  | Change                                                        |
|-----------------------|---------------------------------------------------------------|
| New containers        | None                                                          |
| livekit-agents SDK    | `1.6.5` (unchanged)                                           |
| Backend service code  | agent-worker: `serve_metrics` process-level port + log correlation; observability-kit: `serve_metrics()` (+tests); escalation consent metric |
| Tooling               | `scripts/build_dashboards.py` (new), `scripts/metrics_check.py` (new) |
| alembic head          | `0025_caller_memory` (unchanged)                              |

---

## What's New in This Branch

### Agent-worker answers a scrape (`1d43753`)

- **Process-level, not per job:** a worker that has taken no call yet must still answer a Prometheus scrape — otherwise the fleet view reports it down and lies. `serve_metrics(settings.metrics_port)` binds once at startup.
- **Never raises:** a metrics port that cannot bind must not stop the worker answering the phone.
- Worker log records carry correlation ids (the worker has no request middleware to bind an id).
- Escalation-consent metric wired into `escalation_tools` (+ test updated).

### Dashboards are generated now (`1d43753`)

- `scripts/build_dashboards.py` replaces hand-written dashboard JSON. Why: a Grafana dashboard is ~700 lines of JSON in which the only thing a human gets wrong is the part a machine never does — `gridPos`. Hand-edited coordinates are how a board ends up with a tall card beside a short one, a gap underneath, two panels overlapping. The `Grid` helper computes layout: every stat tile H_STAT, every chart H_CHART, panels wrap and advance automatically.
- `scripts/metrics_check.py` — companion to `health_check.py`: that one answers "is it up", this one answers "is it observable, and has it seen anything yet". Python instead of a Makefile shell recipe on purpose (printf/substitution escaping works in one shell and not another).

---

## Validation

- `scripts/test_committed.ps1 -Ref version_115` → **GREEN, exit 0** — 215 + 204 + 48 + 38 = **505 passed** (+2 vs v114), 0 failed.
- First run hit another mid-run environment outage (dev Postgres container removed again → connection errors); infra relaunched, re-run fully green.
- Version_114 on remotes untouched (`ff99b14`).