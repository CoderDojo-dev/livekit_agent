# Version 114 — Metrics observability tier (Prometheus + Grafana), observability-kit correlation/instrument/metrics

> **Base branch:** `version_113` (`b848043`, pushed state)
> **Commits:** 2 — observability tier `f013aaf`, version doc
> **New containers:** **prometheus**, **grafana** (optional tier: `make observability`)
> **livekit-agents SDK:** 1.6.5 (no bump)
> **Migration:** none (head stays `0025_caller_memory`)
> **Rebuild:** all services (instrumentation wiring), sim Dockerfiles (metrics exposure)

---

## Containers & SDK

| Item                  | Change                                                        |
|-----------------------|---------------------------------------------------------------|
| New containers        | `prometheus` (prom/prometheus v2.55.0, 15d retention), `grafana` (:3001) — started via `make observability`, both join the SAME compose project as the apps |
| livekit-agents SDK    | `1.6.5` (unchanged)                                           |
| Backend service code  | observability-kit: `correlation.py`, `instrument.py`, `metrics.py` (+3 test files); every service main wired; business-api `service_health` real dependency probes |
| Frontend builds       | none                                                          |
| alembic head          | `0025_caller_memory` (unchanged)                              |

---

## What's New in This Branch

### Observability tier (`f013aaf`)

- **Why a new compose file and not `deploy/otel/`:** that is a separate compose project, so its Prometheus lands on its own network and cannot resolve `context-service`. These services join the SAME project as the apps — what lets the scrape config address every service by its compose name. Both stacks run together: this Prometheus also scrapes the OTel collector when one is up, with honor_labels so the same series line up whichever path they arrived by.
- `make observability` / `observability-down` / `metrics`; Grafana on http://localhost:3001 (admin / `GRAFANA_ADMIN_PASSWORD`), Prometheus targets on :9090/targets.
- Provisioned: datasource prometheus.yml, dashboards `platform-health.json` + `agent-decisions.json`.
- 15 days retention — enough to see a weekly cycle and a regression against it, bounded volume.

### Instrumentation (`f013aaf`)

- `observability-kit` grows three modules with tests: `correlation.py` (request/call id propagation), `instrument.py` (service bootstrap), `metrics.py` (counters/histograms).
- Wired into every service main (business-api, token-service, context/decision/execution/knowledge/notification/policy services, nms-sim, ocs-billing-sim, provisioning-sim).
- `service_health` now reports real dependency probes instead of static answers.
- Dockerfiles of the three sims expose metrics ports.

---

## Validation

- `scripts/test_committed.ps1 -Ref version_114` → **GREEN, exit 0** — 215 + 202 + 48 + 38 = **503 passed**, 0 failed.
- Version_113 on remotes untouched (`b848043`).