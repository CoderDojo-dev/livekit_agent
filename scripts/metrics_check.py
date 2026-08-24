#!/usr/bin/env python3
"""Show what each service is exposing on /metrics.

The companion to `health_check.py`: that one answers "is it up", this one answers "is it
observable, and has it seen anything yet".

Written in Python rather than as shell inside the Makefile on purpose. The loop needs printf
formatting, command substitution and a conditional; expressing that in a make recipe means
escaping `$` twice, `\\n` twice and every line continuation, and the result works in one shell
and not another. The repo already invokes `scripts/health_check.py` this way.
"""
from __future__ import annotations

import sys
import urllib.error
import urllib.request

TIMEOUT_SECONDS = 3

# Host ports, as published by infra/docker-compose/docker-compose.apps.yml. Three simulators
# publish on a different port than they listen on (ocs-billing-sim 8109->8107, nms-sim
# 8110->8108, provisioning-sim 8111->8109); these are the ones reachable from the host.
SERVICES: tuple[tuple[str, int], ...] = (
    ("context-service", 8101),
    ("knowledge-service", 8102),
    ("decision-service", 8103),
    ("policy-service", 8104),
    ("execution-service", 8105),
    ("notification-service", 8106),
    ("token-service", 8107),
    ("business-api", 8108),
    ("ocs-billing-sim", 8109),
    ("nms-sim", 8110),
    ("provisioning-sim", 8111),
    # Not a FastAPI service: the worker serves its exposition from a prometheus_client
    # thread (AGENT_WORKER_METRICS_PORT), and it is the only source of voice TTFA/TTFT,
    # provider fallbacks and escalations.
    ("agent-worker", 8112),
)

_ROW = "{:<22} {:<6} {:>11} {:>7}  {}"


def _fetch(port: int) -> str | None:
    """The exposition text, or None when the service cannot be reached."""
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/metrics", timeout=TIMEOUT_SECONDS
        ) as response:
            return response.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, OSError, ValueError):
        return None


def _counts(exposition: str) -> tuple[int, int]:
    """(instruments declared, label combinations observed).

    A Prometheus counter appears in the exposition only once a label combination has been used,
    so a service that has handled no request declares its instruments and reports no series.
    Reporting both is what stops a healthy idle service looking broken.
    """
    declared = sum(1 for line in exposition.splitlines() if line.startswith("# HELP telecom_"))
    series = sum(1 for line in exposition.splitlines() if line.startswith("telecom_"))
    return declared, series


def main() -> int:
    print(_ROW.format("SERVICE", "PORT", "INSTRUMENTS", "SERIES", ""))
    unreachable = 0

    for name, port in SERVICES:
        exposition = _fetch(port)
        if exposition is None:
            unreachable += 1
            print(_ROW.format(name, port, "-", "-", "unreachable"))
            continue
        declared, series = _counts(exposition)
        if not declared:
            note = "no telecom_ instruments - is instrument_app wired?"
        elif not series:
            note = "idle (no request handled yet)"
        else:
            note = ""
        print(_ROW.format(name, port, declared, series, note))

    print()
    print("INSTRUMENTS = metrics declared.  SERIES = label combinations observed so far.")
    print("SERIES 0 means the service has not handled a request yet, not that it is broken.")
    if unreachable:
        print(f"\n{unreachable} service(s) unreachable - are the containers up? (make up)")
    # Unreachable services are reported, not failed on: this is a diagnostic, and returning
    # non-zero would make it useless inside a shell pipeline that runs it to look around.
    return 0


if __name__ == "__main__":
    sys.exit(main())
