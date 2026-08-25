# Version 117 — Escalation messages carry the real booking, SMTP transport retries, richer seed population

> **Base branch:** `version_116` (`3f2038c`, pushed state)
> **Commits:** 2 — bookings + SMTP retries + seeds `fe03790`, version doc
> **New containers:** None
> **livekit-agents SDK:** 1.6.5 (no bump)
> **Migration:** none (head stays `0026_notification_provider_reference`)
> **Rebuild:** agent-worker, notification-service, ticketing-glpi MCP; re-seed recommended (`seed_extra_customers`, `seed_portal_logins`)

---

## Containers & SDK

| Item                  | Change                                                        |
|-----------------------|---------------------------------------------------------------|
| New containers        | None                                                          |
| livekit-agents SDK    | `1.6.5` (unchanged)                                           |
| Backend               | agent-worker (sip_transfer, callback wiring), notification-service (channels retry policy, templates + parity), ticketing-glpi (ticket ops) |
| Seeds                 | `seed_extra_customers.py` (new), `seed_portal_logins.py` (new) — both idempotent |
| alembic head          | `0026_notification_provider_reference` (unchanged)            |

---

## What's New in This Branch

### Escalation messages carry the real callback booking (`fe03790`)

- The queue's `reserve()` assigns a named advisor and a real time — both now travel into the two messages that go out next: the **customer's copy** and the advisor brief (`sip_transfer` reads `callback_booking` for `assigned_advisor_name` / `spoken_when`). `callback_schedule_task` wires the booking into user data.

### SMTP transport retries (`fe03790`)

- `smtp.zoho.com` resolves to BOTH an IPv4 and an IPv6 address behind the well-known NAT64 prefix (64:ff9b::). The container has no working IPv6 route, so roughly one connection in eight died with "OSError 101 Network is unreachable" — measured, 7 of 8 attempts succeeded. Every failure was a customer not receiving a ticket confirmation, for reasons unrelated to them, the message or the mail server.
- Retry policy covers TRANSPORT failures only; an authentication failure means the password is wrong and is never retried.

### Seed population (`fe03790`)

- `seed_extra_customers`: five more callers — three customers cannot show behaviour that only appears across a population: language routing (French/Arabic/English customers each written to in their own language), duplicate guard on tickets, callback contention for the same advisor slot.
- `seed_portal_logins`: idempotent client-portal login for every seeded customer lacking one (only 3 of 8 had one) — half the behaviour worth checking (assistant tab, request list, billing, per-account preferences) is only reachable signed in AS that customer.

---

## Validation

- `scripts/test_committed.ps1 -Ref version_117` → **GREEN, exit 0** — 217 + 231 + 88 + 38 = **574 passed** (+24 vs v116), 0 failed.
- Version_116 on remotes untouched (`3f2038c`).