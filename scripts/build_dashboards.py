"""Generate the Grafana dashboards under infra/observability/grafana/dashboards/.

    python scripts/build_dashboards.py

WHY A GENERATOR AND NOT HAND-WRITTEN JSON
-----------------------------------------
A Grafana dashboard is ~700 lines of JSON in which the only thing a human gets wrong is the part
a machine never does: `gridPos`. Hand-edited coordinates are how a board ends up with a tall card
beside a short one, a gap underneath, and two panels overlapping at one corner.

`Grid` computes the layout instead. Every stat tile is H_STAT high, every chart H_CHART, and
panels wrap and advance automatically - so the two boards use exactly two panel heights between
them, which is what makes a screen full of cards read as one design rather than a pile.

It also keeps the SEMANTICS in one place: the ratio idiom (`or vector(0)` on the numerator,
`> 0` on the denominator) is written once in the helper and applied identically everywhere, so
"no traffic" can never render as "0% errors" on one panel and correctly as an empty state on
another.

Regenerate after editing, and commit the JSON: Grafana provisions from the files, and
`allowUiUpdates: false` means a board edited in the browser is lost with the container.
"""
from __future__ import annotations

import json
import pathlib

DS = {"type": "prometheus", "uid": "prometheus"}

# --- one design system, applied everywhere -----------------------------------------------------
H_ROW = 1      # section header
H_STAT = 4     # every KPI tile
H_CHART = 8    # every chart and table
W_FULL, W_HALF, W_THIRD, W_QUARTER = 24, 12, 8, 6

GREEN, ORANGE, RED, BLUE, PURPLE, GREY = (
    "green", "orange", "red", "blue", "purple", "text",
)


class Grid:
    """Lays panels out left to right, wrapping and advancing y automatically."""

    def __init__(self) -> None:
        self.panels: list[dict] = []
        self._x = 0
        self._y = 0
        self._row_h = 0
        self._id = 0

    def _next_id(self) -> int:
        self._id += 1
        return self._id

    def _place(self, w: int, h: int) -> dict:
        if self._x + w > W_FULL:
            self._y += self._row_h
            self._x = 0
            self._row_h = 0
        pos = {"h": h, "w": w, "x": self._x, "y": self._y}
        self._x += w
        self._row_h = max(self._row_h, h)
        return pos

    def newline(self) -> None:
        if self._x:
            self._y += self._row_h
            self._x = 0
            self._row_h = 0

    def row(self, title: str) -> None:
        self.newline()
        self.panels.append({
            "id": self._next_id(), "type": "row", "title": title,
            "gridPos": {"h": H_ROW, "w": W_FULL, "x": 0, "y": self._y},
            "collapsed": False, "panels": [],
        })
        self._y += H_ROW

    def add(self, panel: dict, w: int, h: int) -> None:
        panel["id"] = self._next_id()
        panel["gridPos"] = self._place(w, h)
        panel["datasource"] = DS
        self.panels.append(panel)


def _targets(exprs: list[tuple[str, str]], instant: bool = False) -> list[dict]:
    return [
        {
            "refId": chr(ord("A") + index),
            "expr": expr,
            "legendFormat": legend,
            **({"instant": True} if instant else {}),
        }
        for index, (expr, legend) in enumerate(exprs)
    ]


def stat(title: str, expr: str, *, unit: str = "short", decimals: int = 0,
         steps: list[tuple[str, float | None]] | None = None, desc: str = "",
         no_value: str = "aucune donnée", legend: str = "", spark: bool = True) -> dict:
    """A KPI tile: the current value, over the shape of how it got there.

    Two deliberate choices, both about legibility rather than data:

    * The query is a RANGE query, not instant. An instant query returns one point, so the tile
      can only be a number - and Grafana then sizes that number to fill the whole card, which is
      the billboard effect that makes a dashboard look unfinished. A range query gives the same
      value (`lastNotNull`) plus the series behind it.
    * `graphMode: area` draws that series as a sparkline. It reclaims the space the oversized
      digits were using, so the number lands at a readable size AND carries context: 6 refusals
      is a different fact depending on whether it is a flat line or a spike.

    `colorMode: background_solid` on top would drown the sparkline, so the colour stays on the
    value and the thresholds keep their meaning.
    """
    thresholds = steps or [(GREY, None)]
    return {
        "type": "stat", "title": title, "description": desc,
        "targets": _targets([(expr, legend)]),
        "options": {
            "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
            "textMode": "value", "colorMode": "value",
            "graphMode": "area" if spark else "none",
            "justifyMode": "center", "wideLayout": True,
        },
        "fieldConfig": {
            "defaults": {
                "unit": unit, "decimals": decimals, "noValue": no_value,
                "thresholds": {
                    "mode": "absolute",
                    "steps": [{"color": c, "value": v} for c, v in thresholds],
                },
                "mappings": [],
            },
            "overrides": [],
        },
    }


def timeseries(title: str, exprs: list[tuple[str, str]], *, unit: str = "short",
               desc: str = "", fill: int = 10, stack: bool = False,
               decimals: int | None = None, no_value: str = "aucune donnée",
               overrides: list[dict] | None = None, calcs: list[str] | None = None,
               maximum: float | None = None) -> dict:
    defaults: dict = {
        "unit": unit, "noValue": no_value,
        "custom": {
            "fillOpacity": fill, "lineWidth": 2, "showPoints": "never",
            "gradientMode": "opacity" if fill else "none",
            "stacking": {"mode": "normal" if stack else "none", "group": "A"},
            "lineInterpolation": "smooth",
        },
        "color": {"mode": "palette-classic"},
    }
    if decimals is not None:
        defaults["decimals"] = decimals
    if maximum is not None:
        defaults["max"] = maximum
        defaults["min"] = 0
    return {
        "type": "timeseries", "title": title, "description": desc,
        "targets": _targets(exprs),
        "options": {
            "legend": {
                "displayMode": "table", "placement": "right", "showLegend": True,
                "calcs": calcs or ["mean", "max"],
            },
            "tooltip": {"mode": "multi", "sort": "desc"},
        },
        "fieldConfig": {"defaults": defaults, "overrides": overrides or []},
    }


def bargauge(title: str, expr: str, legend: str, *, desc: str = "",
             unit: str = "short", no_value: str = "aucune donnée") -> dict:
    return {
        "type": "bargauge", "title": title, "description": desc,
        "targets": _targets([(expr, legend)], instant=True),
        "options": {
            # "lcd" segments the bar instead of drawing one flat block. With two or three rules -
            # which is the common case - a gradient bar reads as a mostly-empty rectangle beside
            # an oversized number; segments give the row visual weight of its own.
            "displayMode": "lcd", "orientation": "horizontal",
            "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
            # The bar carries the colour; the value stays neutral so it reads as a label rather
            # than competing with it.
            "showUnfilled": True, "valueMode": "text", "minVizWidth": 8, "minVizHeight": 16,
            "namePlacement": "left",
        },
        "fieldConfig": {
            "defaults": {
                "unit": unit, "decimals": 0, "noValue": no_value,
                "color": {"mode": "continuous-BlPu"},
            },
            "overrides": [],
        },
    }


def table(title: str, expr: str, *, desc: str = "", unit: str = "short",
          decimals: int = 3, rename: dict | None = None,
          exclude: dict | None = None, no_value: str = "aucune donnée") -> dict:
    return {
        "type": "table", "title": title, "description": desc,
        "targets": [{"refId": "A", "expr": expr, "format": "table", "instant": True}],
        "transformations": [{
            "id": "organize",
            "options": {
                "excludeByName": {"Time": True, **(exclude or {})},
                "renameByName": rename or {},
            },
        }],
        "options": {"cellHeight": "sm", "footer": {"show": False}},
        "fieldConfig": {
            "defaults": {
                "unit": unit, "decimals": decimals, "noValue": no_value,
                "custom": {"align": "auto", "cellOptions": {"type": "auto"}},
            },
            "overrides": [],
        },
    }


def piechart(title: str, expr: str, legend: str, *, desc: str = "",
             overrides: list[dict] | None = None, no_value: str = "aucune donnée") -> dict:
    return {
        "type": "piechart", "title": title, "description": desc,
        "targets": _targets([(expr, legend)], instant=True),
        "options": {
            "pieType": "donut", "displayLabels": ["percent"],
            "legend": {"displayMode": "table", "placement": "right",
                       "values": ["value"], "showLegend": True},
            "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
        },
        "fieldConfig": {
            "defaults": {"decimals": 0, "noValue": no_value},
            "overrides": overrides or [],
        },
    }


def fixed_colour(name: str, colour: str) -> dict:
    """Pin one series to one colour, so a verdict is the same colour on every board."""
    return {
        "matcher": {"id": "byName", "options": name},
        "properties": [{"id": "color", "value": {"mode": "fixed", "fixedColor": colour}}],
    }


def dashboard(uid: str, title: str, description: str, tags: list[str],
              grid: Grid, refresh: str = "30s", window: str = "now-6h",
              templating: dict | None = None) -> dict:
    return {
        "uid": uid, "title": title, "description": description, "tags": tags,
        "timezone": "Africa/Tunis", "editable": False, "schemaVersion": 39, "version": 1,
        "refresh": refresh, "time": {"from": window, "to": "now"},
        "templating": templating or {"list": []},
        "graphTooltip": 1,  # shared crosshair: two charts of the same incident line up
        "panels": grid.panels,
    }


# ==============================================================================================
# 1. Platform health
# ==============================================================================================
IDLE = "aucun trafic sur la période"

g = Grid()
g.row("Vue d'ensemble")

g.add(stat(
    "Services actifs", 'sum(up{job="telecom-services"})',
    desc="Prometheus' own view of the last scrape. A service that is down cannot report itself "
         "down, which is why this reads the scrape and not a metric the service emits.",
    steps=[(RED, None), (ORANGE, 6), (GREEN, 12)], no_value="scrape indisponible", spark=False,
), W_QUARTER, H_STAT)

g.add(stat(
    "Requêtes / s", 'sum(rate(telecom_http_requests_total{service=~"$service"}[$__rate_interval]))',
    unit="reqps", decimals=2, steps=[(BLUE, None)], no_value=IDLE,
), W_QUARTER, H_STAT)

g.add(stat(
    "Erreurs 5xx",
    '(sum(rate(telecom_http_requests_total{service=~"$service", status=~"5.."}[$__rate_interval]))'
    ' or vector(0))'
    ' / (sum(rate(telecom_http_requests_total{service=~"$service"}[$__rate_interval])) > 0)',
    unit="percentunit", decimals=2,
    steps=[(GREEN, None), (ORANGE, 0.01), (RED, 0.05)], no_value=IDLE,
    desc="A handler that raises is counted: the metrics middleware records 500 in a finally "
         "block, so an exception cannot make a request vanish from the numbers.",
), W_QUARTER, H_STAT)

g.add(stat(
    "Latence p95",
    'histogram_quantile(0.95, sum by (le) (rate(telecom_http_request_duration_seconds_bucket'
    '{service=~"$service"}[$__rate_interval])))',
    unit="s", decimals=3,
    steps=[(GREEN, None), (ORANGE, 0.5), (RED, 2)], no_value=IDLE,
), W_QUARTER, H_STAT)

g.row("Trafic")
g.add(timeseries(
    "Débit par service",
    [('sum by (service) (rate(telecom_http_requests_total{service=~"$service"}[$__rate_interval]))',
      "{{service}}")],
    unit="reqps", stack=True, no_value=IDLE, calcs=["mean", "max"],
), W_HALF, H_CHART)
g.add(timeseries(
    "Erreurs 5xx par service",
    [('sum by (service) (rate(telecom_http_requests_total{service=~"$service", status=~"5.."}'
      '[$__rate_interval]))', "{{service}}")],
    unit="reqps", fill=20, no_value="aucune erreur — c'est le bon état",
    calcs=["sum"],
), W_HALF, H_CHART)

g.row("Latence")
g.add(timeseries(
    "p95 par service",
    [('histogram_quantile(0.95, sum by (service, le) (rate('
      'telecom_http_request_duration_seconds_bucket{service=~"$service"}[$__rate_interval])))',
      "{{service}}")],
    unit="s", fill=0, no_value=IDLE, calcs=["mean", "max"],
), W_HALF, H_CHART)
g.add(table(
    "Routes les plus lentes (p95)",
    'topk(10, histogram_quantile(0.95, sum by (service, route, le) (rate('
    'telecom_http_request_duration_seconds_bucket{service=~"$service"}[$__rate_interval]))))',
    desc="Ranked by route TEMPLATE. One series per declared route, never one per identifier - "
         "which is what makes this table finite.",
    unit="s", rename={"Value": "p95"}, no_value=IDLE,
), W_HALF, H_CHART)

platform = dashboard(
    "telecom-platform-health",
    "Plateforme — santé des services",
    "Traffic, errors and latency across the twelve scraped processes. Every series comes from "
    "telecom_http_*, recorded by instrument_app on every service.",
    ["telecom", "platform"], g,
    templating={"list": [{
        "name": "service", "label": "Service", "type": "query", "datasource": DS,
        "query": "label_values(telecom_http_requests_total, service)",
        "refresh": 2, "includeAll": True, "multi": True,
        "current": {"text": "All", "value": "$__all"},
    }]},
)

# ==============================================================================================
# 2. Agent decisions
# ==============================================================================================
VERDICT_COLOURS = [
    fixed_colour("authorized", GREEN),
    fixed_colour("refused", RED),
    fixed_colour("escalate", ORANGE),
]
NO_CALL = "aucun appel sur la période"

g = Grid()
g.row("Noyau de sécurité — ce que la politique a décidé")

for label, verdict, colour in (
    ("Autorisés", "authorized", GREEN), ("Refusés", "refused", RED),
    ("Escaladés", "escalate", ORANGE),
):
    g.add(stat(
        label,
        f'sum(increase(telecom_policy_verdicts_total{{verdict="{verdict}"}}[$__range])) or vector(0)',
        steps=[(colour, None)], no_value="0",
    ), W_QUARTER, H_STAT)

g.add(stat(
    "Part autorisée",
    '(sum(increase(telecom_policy_verdicts_total{verdict="authorized"}[$__range])) or vector(0))'
    ' / (sum(increase(telecom_policy_verdicts_total[$__range])) > 0)',
    unit="percentunit", decimals=1,
    steps=[(RED, None), (ORANGE, 0.5), (GREEN, 0.75)], no_value=NO_CALL,
    desc="The platform's most load-bearing ratio. It moves before anything else does when a "
         "threshold, a catalogue or an upstream changes.",
), W_QUARTER, H_STAT)

g.add(timeseries(
    "Verdicts dans le temps",
    [("sum by (verdict) (rate(telecom_policy_verdicts_total[$__rate_interval]))", "{{verdict}}")],
    unit="ops", stack=True, overrides=VERDICT_COLOURS, no_value=NO_CALL, calcs=["sum"],
), W_HALF + W_QUARTER, H_CHART)
g.add(piechart(
    "Répartition", 'sum by (verdict) (increase(telecom_policy_verdicts_total[$__range]))',
    "{{verdict}}", overrides=VERDICT_COLOURS, no_value=NO_CALL,
), W_QUARTER, H_CHART)

g.add(bargauge(
    "Règles qui refusent le plus",
    'topk(8, sum by (rule) (increase(telecom_policy_verdicts_total{verdict="refused"}[$__range])))',
    "{{rule}}", no_value="aucun refus sur la période",
    desc="A rule at the top is either doing its job or mis-tuned; the two are told apart by "
         "whether the callers hitting it should have been refused.",
), W_HALF, H_CHART)
g.add(bargauge(
    "Règles qui escaladent le plus",
    'topk(8, sum by (rule) (increase(telecom_policy_verdicts_total{verdict="escalate"}[$__range])))',
    "{{rule}}", no_value="aucune escalade sur la période",
    desc="An escalation is a human being asked to do something. This is the work the platform "
         "hands to people, ranked.",
), W_HALF, H_CHART)

g.row("Exécution — ce qui a réellement eu lieu")
g.add(stat(
    "Actions exécutées",
    'sum(increase(telecom_actions_total{status="succeeded"}[$__range])) or vector(0)',
    steps=[(GREEN, None)], no_value="0",
), W_THIRD, H_STAT)
g.add(stat(
    "Rejeux idempotents",
    'sum(increase(telecom_actions_total{status="replayed"}[$__range])) or vector(0)',
    steps=[(BLUE, None)], no_value="0",
    desc="A replay is a retried call answered from the ledger, NOT a second action. A rising "
         "count means callers are retrying, which is a symptom worth reading.",
), W_THIRD, H_STAT)
g.add(stat(
    "Projections en échec",
    'sum(increase(telecom_actions_total{status="projection_failed"}[$__range])) or vector(0)',
    steps=[(GREEN, None), (RED, 1)], no_value="0",
    desc="The legacy system took the action but the local effect did not land. The gap worth "
         "watching: read and write disagree until someone repairs it.",
), W_THIRD, H_STAT)

g.add(table(
    "Actions par type et issue",
    "sum by (action, status) (increase(telecom_actions_total[$__range]))",
    unit="short", decimals=0, rename={"Value": "nombre"},
    no_value="aucune action exécutée sur la période",
), W_HALF, H_CHART)
g.add(timeseries(
    "Escalades par déclencheur",
    [("sum by (trigger) (rate(telecom_escalations_total[$__rate_interval]))", "{{trigger}}")],
    unit="ops", fill=20, no_value="aucune escalade sur la période", calcs=["sum"],
), W_HALF, H_CHART)

g.row("Confirmations écrites et fournisseurs")
g.add(timeseries(
    "Notifications non délivrées, par canal",
    [('(sum by (channel) (rate(telecom_notifications_total{status="failed"}[$__rate_interval]))'
      ' or 0 * sum by (channel) (rate(telecom_notifications_total[$__rate_interval])))'
      ' / (sum by (channel) (rate(telecom_notifications_total[$__rate_interval])) > 0)',
      "{{channel}}")],
    unit="percentunit", maximum=1, decimals=2,
    no_value="aucune notification envoyée sur la période", calcs=["max"],
    desc="The service never fakes a send: an unconfigured channel or a provider refusal writes a "
         "billing.notifications row with the reason, and lands here.",
), W_HALF, H_CHART)
g.add(bargauge(
    "Bascules de fournisseur (STT / LLM / TTS / WebRTC)",
    "sum by (component) (increase(telecom_provider_fallbacks_total[$__range]))",
    "{{component}}", no_value="aucune bascule — le fournisseur principal a tenu",
    desc="Every activation is the primary provider having failed. A component that climbs is a "
         "vendor problem before it is a quality problem.",
), W_HALF, H_CHART)

g.row("Voix — ce que l'appelant attend (CDC §10)")
g.add(stat(
    "TTFA p95",
    "histogram_quantile(0.95, sum by (le) (rate(telecom_voice_ttfa_seconds_bucket"
    "[$__rate_interval])))",
    unit="s", decimals=2, steps=[(GREEN, None), (ORANGE, 1), (RED, 2)], no_value=NO_CALL,
    desc="Silence the caller actually hears. The CDC's 'temps de réponse raisonnable pour "
         "interaction vocale', measured rather than asserted.",
), W_QUARTER, H_STAT)
g.add(stat(
    "TTFT p95",
    "histogram_quantile(0.95, sum by (le) (rate(telecom_voice_ttft_seconds_bucket"
    "[$__rate_interval])))",
    unit="s", decimals=2, steps=[(GREEN, None), (ORANGE, 0.8), (RED, 1.5)], no_value=NO_CALL,
    desc="The share of that silence which is the model. When TTFA moves and this does not, the "
         "bottleneck is STT, TTS or the network.",
), W_QUARTER, H_STAT)
g.add(stat(
    "Appels mesurés",
    "sum(increase(telecom_voice_ttfa_seconds_count[$__range])) or vector(0)",
    steps=[(BLUE, None)], no_value="0",
    desc="How many turns produced a TTFA sample. Zero here explains an empty voice section: no "
         "call has been handled, not a broken metric.",
), W_HALF, H_STAT)

g.add(timeseries(
    "Time-to-first-audio par langue",
    [("histogram_quantile(0.50, sum by (language, le) (rate(telecom_voice_ttfa_seconds_bucket"
      "[$__rate_interval])))", "p50 {{language}}"),
     ("histogram_quantile(0.95, sum by (language, le) (rate(telecom_voice_ttfa_seconds_bucket"
      "[$__rate_interval])))", "p95 {{language}}")],
    unit="s", fill=0, no_value=NO_CALL, calcs=["mean", "max"],
    desc="Split by language: the STT and TTS presets differ per language, and so does latency.",
), W_HALF, H_CHART)
g.add(timeseries(
    "Time-to-first-token du LLM",
    [("histogram_quantile(0.95, sum by (language, le) (rate(telecom_voice_ttft_seconds_bucket"
      "[$__rate_interval])))", "p95 {{language}}")],
    unit="s", fill=0, no_value=NO_CALL, calcs=["mean", "max"],
), W_HALF, H_CHART)

agent = dashboard(
    "telecom-agent-decisions",
    "Agent IA — décisions, actions et voix",
    "What the safety core decided, what the execution service did about it, and how fast the "
    "caller heard something. These are the series that describe THIS platform rather than any "
    "HTTP service.",
    ["telecom", "agent", "policy"], g, window="now-24h",
)

out = pathlib.Path("infra/observability/grafana/dashboards")
for name, doc in (("platform-health", platform), ("agent-decisions", agent)):
    path = out / f"{name}.json"
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    charts = [p for p in doc["panels"] if p["type"] != "row"]
    print(f"{path.name:24s} rows={len(doc['panels']) - len(charts):2d} panels={len(charts):2d}")
