# Observabilité

```bash
make observability   # Prometheus :9090  ·  Grafana :3001
make metrics         # what each service is exposing right now
make observability-down
```

Grafana provisions itself: the Prometheus datasource and both dashboards are files in this
directory, not state inside a container volume.

---

## Ce qui a changé, et pourquoi

Traceability used to be OpenTelemetry and nothing else. Every piece of it — the `traceparent`
header, the `ttfa`/`ttft` histograms, the fallback and escalation counters — was gated on
`OTEL_EXPORTER_OTLP_ENDPOINT` being set and a collector running. In a default deployment there
was no collector, so:

- `inject_trace_context` wrote no header, and **no request carried a correlation id at all**;
- `record_ttfa` and friends wrote to nowhere;
- nothing scraped anything.

Both halves are now unconditional, without weakening the OTel path:

| | Before | Now |
|---|---|---|
| Correlation id | only with a collector | **always**, stdlib only |
| Metrics | only with a collector | **always**, pulled from `/metrics` |
| Traces | with a collector | unchanged — still with a collector |

The recording helpers write to **both** backends. Turning OTLP on adds traces; it does not move
the metrics.

---

## Le correlation id

Every request gets one, in this order:

1. the caller's own `X-Correlation-ID` (or `X-Request-ID`, which is what gateways send);
2. the trace id inside a W3C `traceparent`, when there is one — so a log line and a span carry
   **the same value** and join without a lookup table;
3. a freshly minted 32-hex id, in the same shape as a trace id.

It is bound to a `contextvar`, so it follows the handler, the clients it calls, the background
tasks it schedules, and every log line any of them emit. It is echoed on the response, and
spliced into each log handler's **existing** format — the deployment's timestamps and layout
survive; only the id is added. `LOG_CORRELATION_FORMAT=0` opts out.

**Where it does not reach.** Uvicorn writes its access line while the response body is *sent*,
after the middleware has returned and the binding is gone; that line prints `-`. The binding is
not simply left in place, because an HTTP/1.1 keep-alive connection serves several requests from
one task and an un-reset contextvar would hand request N's id to request N+1 — a false trail
through an incident, which is worse than a missing one. Nothing is lost: that line's content
(method, route, status, duration) is already a Prometheus series, and an unhandled exception is
logged separately **with** the id before Starlette turns it into a 500.

---

## Les métriques

`instrument_app(app, "name")` — one call per service — wires correlation, Prometheus, `/metrics`,
and OTel tracing. Each layer degrades to a pass-through when its dependency is absent.

| Metric | Labels | Answers |
|---|---|---|
| `telecom_http_requests_total` | service, method, route, status | traffic, error rate |
| `telecom_http_request_duration_seconds` | service, method, route | latency, slowest routes |
| `telecom_policy_verdicts_total` | action, verdict, **rule** | what the safety core decided, and on which rule |
| `telecom_actions_total` | action, status | executed / replayed / projection_failed |
| `telecom_escalations_total` | trigger | work handed to humans |
| `telecom_notifications_total` | channel, status | written confirmations that did **not** go out |
| `telecom_provider_fallbacks_total` | component | STT/LLM/TTS/WebRTC primary failures |
| `telecom_voice_ttfa_seconds` | language | silence the caller hears (CDC §10) |
| `telecom_voice_ttft_seconds` | language | how much of it is the model |

### La cardinalité est tout le sujet

A label set is a time series. `route` carries the **router's template** —
`/billing/{customer_id}/invoices` is one series; the resolved path would be one series *per
customer, forever*. An unmatched request collapses into a single `<unmatched>` bucket so a path
scanner cannot mint series. Every other label is a bounded vocabulary (CHECK constraints, action
allowlists), and `_bounded` truncates anything that reaches a label from outside them.

That is also why `/metrics` is exempt from `INTERNAL_API_KEY` alongside `/health`: no customer
id, no msisdn, no amount and no free text can reach a label, so the exposition describes traffic
shape and nothing about a customer. The ports are bound to `127.0.0.1`.

### `SERIES 0` n'est pas une panne

A counter appears in the exposition only once a label combination has been observed. A service
that has handled no request declares its instruments and reports no series. `make metrics` shows
both columns for exactly that reason.

---

## Les tableaux de bord

- **Plateforme — santé des services**: up/down, throughput, 5xx share, p95, slowest routes.
- **Agent IA — décisions, actions et voix**: verdict share and its trend, the rules that refuse
  and escalate most, the action ledger by outcome, escalation triggers, undelivered
  notifications, provider fallbacks, and TTFA/TTFT by language.

The second is the one worth watching. The first could describe any HTTP service; the second
describes *this* platform, and the verdict share is its most load-bearing ratio — it moves before
anything else does when a threshold, a catalogue or an upstream changes.

Dashboards are edited as JSON here, not in the browser (`allowUiUpdates: false`): a dashboard
edited in a container and never exported disappears with it. The JSON is produced by
`scripts/build_dashboards.py` — run it after a change and commit the result. The generator owns
the grid maths (two panel heights across both boards, no overlaps, no gaps) and the ratio idiom,
so a new panel cannot drift from the rest by hand.

### `No data` versus « aucun … »

A panel showing Grafana's bare `No data` cannot be told apart from a broken one. Every panel here
declares its own empty state instead, in words that say which it is: *« aucune erreur — c'est le
bon état »* is a result, *« aucun appel sur la période »* is an absence of input, and
*« aucune notification envoyée sur la période »* names what is missing. A ratio never renders 0%
when nothing happened — the denominator is guarded with `> 0`, so the panel falls to its empty
state rather than reporting "verified healthy" about traffic that did not exist.

---

## Le collector OTel

Deliberately **not** a scrape target in `prometheus.yml`. It is not started by
`make observability`, so a job for it would be a permanently red target — and a board with a
target that is always down teaches people to ignore red.

Nothing is lost: the instruments it would forward are the same ones every service already
exposes. Run `deploy/otel/docker-compose.yml` and set `OTEL_EXPORTER_OTLP_ENDPOINT` when you want
**traces**.
