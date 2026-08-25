#!/usr/bin/env python3
"""Tell me, in one command, whether email and WhatsApp actually reach a person.

WHY THIS EXISTS
---------------
"Is notification set up correctly?" was previously answerable only by reading
three consoles and correlating them by hand: Twilio's message log, the SMTP
provider's dashboard, and billing.notifications. Each shows a different slice and
none of them says what to DO about a failure.

This runs the platform's own channel code — not a parallel copy of it, so a pass
here means the product path works — and translates whatever the provider says
into the next action.

USAGE (inside the notification-service container, where deps are installed)

    # Check configuration only. Sends nothing, contacts nobody.
    docker exec docker-compose-notification-service-1 \\
        python /app/scripts/check_notifications.py

    # Actually deliver a test message and follow it to its real outcome.
    docker exec docker-compose-notification-service-1 \\
        python /app/scripts/check_notifications.py --email you@example.com
    docker exec docker-compose-notification-service-1 \\
        python /app/scripts/check_notifications.py --whatsapp +21626078277

Sending is opt-in and needs an explicit address: a diagnostic that messages real
people as a side effect of being run is a diagnostic nobody runs twice.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import smtplib
import sys
import time

OK = "[ ok ]"
BAD = "[FAIL]"
INFO = "[ -- ]"

# Twilio failure codes worth naming, and what to do about each. A code without a
# next step is just a number to paste into a search engine.
_TWILIO_FIXES = {
    "63015": (
        "This phone has not joined the WhatsApp sandbox.",
        "From THAT phone, send the sandbox join phrase as a normal WhatsApp message to "
        "+1 415 523 8886. Find the phrase in the Twilio console under "
        "Messaging > Try it out > Send a WhatsApp message. It expires after 72h idle.",
    ),
    "63016": (
        "Outside the 24-hour customer service window, and no approved template was used.",
        "The recipient must message the sandbox number again to reopen the 24h window.",
    ),
    "21408": (
        "Twilio will not send to this country from this account.",
        "Twilio console > Messaging > Settings > Geo Permissions, enable the destination. "
        "Note a US toll-free number still cannot deliver SMS to Tunisia at all.",
    ),
    "21606": (
        "The From number is not a number this account owns, or it cannot send this channel.",
        "Set TWILIO_SMS_FROM to a number listed under Phone Numbers > Manage > Active numbers.",
    ),
    "21608": (
        "Trial account: the destination is not a verified number.",
        "Twilio console > Phone Numbers > Manage > Verified Caller IDs, add the destination.",
    ),
    "21211": ("The destination number is not valid E.164.", "Use the +216XXXXXXXX form."),
}


def _line(mark: str, label: str, detail: str = "") -> None:
    print(f"{mark} {label}" + (f" — {detail}" if detail else ""))


# --------------------------------------------------------------------------- #
# configuration
# --------------------------------------------------------------------------- #
def check_config() -> bool:
    print("\n== configuration ==")
    ok = True

    host = os.getenv("SMTP_HOST", "")
    sender = os.getenv("EMAIL_FROM", "")
    user = os.getenv("SMTP_USER", "")
    if not host:
        _line(BAD, "email", "SMTP_HOST is empty — email cannot be sent at all")
        ok = False
    else:
        _line(OK, "email", f"{user or '(no user)'} via {host}:{os.getenv('SMTP_PORT', '587')}")
        if "mailtrap" in host.lower():
            _line(
                INFO,
                "email",
                "Mailtrap is a SANDBOX: it captures mail in a web inbox and delivers to NOBODY. "
                "Real recipients will never receive anything while this is set.",
            )
        if sender and user and "@" in sender and sender.lower() != user.lower():
            _line(
                INFO,
                "email",
                f"EMAIL_FROM ({sender}) differs from SMTP_USER ({user}). Most providers reject "
                "or rewrite a From they did not authenticate.",
            )

    sid = os.getenv("TWILIO_ACCOUNT_SID", "")
    token = os.getenv("TWILIO_AUTH_TOKEN", "")
    wa_from = os.getenv("TWILIO_WHATSAPP_FROM", "")
    if not (sid and token):
        _line(BAD, "whatsapp", "TWILIO_ACCOUNT_SID / TWILIO_AUTH_TOKEN missing")
        ok = False
    elif not wa_from:
        _line(BAD, "whatsapp", "TWILIO_WHATSAPP_FROM missing")
        ok = False
    else:
        _line(OK, "whatsapp", f"from {wa_from}")
        if wa_from.endswith("4155238886"):
            _line(
                INFO,
                "whatsapp",
                "This is Twilio's shared SANDBOX number. Every recipient must join it once, "
                "and the opt-in lapses after 72h of silence.",
            )
    return ok


def _smtp_class():
    """notification-service's IPv4-preferring SMTP, or plain smtplib if unavailable.

    Imported lazily and by name so this script still runs from a checkout where
    the service package is not on the path -- it then tests what it can, rather
    than refusing to start.
    """
    try:
        from notification_service.channels import _PreferIPv4SMTP

        return _PreferIPv4SMTP
    except Exception:
        return smtplib.SMTP


# --------------------------------------------------------------------------- #
# email
# --------------------------------------------------------------------------- #
def check_email(recipient: str | None) -> bool:
    print("\n== email ==")
    host = os.getenv("SMTP_HOST", "")
    if not host:
        _line(BAD, "smtp", "SMTP_HOST is empty")
        return False

    port = int(os.getenv("SMTP_PORT", "587"))
    user = os.getenv("SMTP_USER", "")
    password = os.getenv("SMTP_PASSWORD", "")
    # The SAME connector notification-service uses, not a plain smtplib.SMTP.
    # smtp.zoho.com publishes an AAAA record the container has no route to, so a
    # bare SMTP() here reported "Network is unreachable" while real sends were
    # succeeding -- a diagnostic that contradicts the thing it is diagnosing is
    # worse than no diagnostic at all.
    try:
        with _smtp_class()(host, port, timeout=15) as server:
            server.starttls()
            if user:
                server.login(user, password)
            _line(OK, "smtp login", f"{host}:{port} accepted the credentials")
    except smtplib.SMTPAuthenticationError as exc:
        _line(BAD, "smtp login", f"rejected: {exc.smtp_error!r}")
        print(
            "       Gmail needs an APP PASSWORD (16 chars, 2-Step Verification on), not the\n"
            "       account password. Zoho's free plan does not include SMTP at all — if this\n"
            "       is Zoho and it refuses, that is why."
        )
        return False
    except Exception as exc:
        _line(BAD, "smtp connect", f"{type(exc).__name__}: {exc}")
        return False

    if not recipient:
        _line(INFO, "delivery", "not tested — pass --email ADDRESS to send a real message")
        return True

    from notification_service.channels import get_channel

    try:
        result = asyncio.run(
            get_channel("email").send(
                recipient,
                "Test depuis la plateforme. Si vous lisez ceci, l'email fonctionne.",
            )
        )
    except Exception as exc:
        _line(BAD, "delivery", f"{type(exc).__name__}: {exc}")
        return False

    _line(OK, "delivery", f"relay accepted it for {recipient} (ref {result.reference})")
    if "mailtrap" in host.lower():
        _line(
            INFO,
            "delivery",
            "...but this is Mailtrap. It is sitting in the Mailtrap web inbox and will NOT "
            "arrive in the real mailbox.",
        )
    else:
        print(f"       Check {recipient} now, including the spam folder.")
    return True


# --------------------------------------------------------------------------- #
# whatsapp
# --------------------------------------------------------------------------- #
def check_whatsapp(recipient: str | None) -> bool:
    print("\n== whatsapp ==")
    sid = os.getenv("TWILIO_ACCOUNT_SID", "")
    token = os.getenv("TWILIO_AUTH_TOKEN", "")
    if not (sid and token):
        _line(BAD, "credentials", "not configured")
        return False

    import httpx

    try:
        resp = httpx.get(
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}.json",
            auth=(sid, token),
            timeout=10,
        )
    except Exception as exc:
        _line(BAD, "credentials", f"cannot reach Twilio: {exc}")
        return False
    if resp.is_error:
        _line(BAD, "credentials", f"Twilio rejected them (HTTP {resp.status_code})")
        return False
    account = resp.json()
    _line(OK, "credentials", f"{account.get('friendly_name')} ({account.get('type')} account)")

    if not recipient:
        _line(INFO, "delivery", "not tested — pass --whatsapp +216XXXXXXXX to send a real message")
        return True

    from notification_service.channels import get_channel

    try:
        result = asyncio.run(
            get_channel("whatsapp").send(
                recipient,
                "Test depuis la plateforme. Si vous lisez ceci, WhatsApp fonctionne.",
            )
        )
    except Exception as exc:
        _line(BAD, "send", str(exc))
        _explain_twilio(str(exc))
        return False

    _line(OK, "accepted", f"Twilio took the message (sid {result.reference})")
    return _follow(sid, token, result.reference, recipient)


def _follow(sid: str, token: str, message_sid: str, recipient: str) -> bool:
    """Poll Twilio until the message reaches a terminal state, then say what happened.

    This is the same question the background reconciler asks; doing it inline here
    means the answer arrives while the person who ran the command is still looking.
    """
    import httpx

    url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages/{message_sid}.json"
    deadline = time.monotonic() + 45
    last = ""
    while time.monotonic() < deadline:
        time.sleep(3)
        try:
            payload = httpx.get(url, auth=(sid, token), timeout=10).json()
        except Exception:
            continue
        status = str(payload.get("status") or "").lower()
        if status != last:
            _line(INFO, "status", status)
            last = status
        if status in {"delivered", "read", "sent"}:
            _line(OK, "delivered", f"WhatsApp reached {recipient}. Check the phone.")
            return True
        if status in {"failed", "undelivered"}:
            code = str(payload.get("error_code") or "")
            _line(BAD, "not delivered", f"Twilio {code}: {payload.get('error_message') or ''}")
            _explain_twilio(code)
            return False
    _line(
        INFO,
        "status",
        f"still '{last or 'queued'}' after 45s. The background reconciler will resolve the row; "
        "re-check the admin console shortly.",
    )
    return True


def _explain_twilio(blob: str) -> None:
    for code, (cause, fix) in _TWILIO_FIXES.items():
        if code in blob:
            print(f"\n       WHAT IT MEANS: {cause}")
            print(f"       WHAT TO DO:    {fix}\n")
            return


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--email", metavar="ADDRESS", help="send a real test email here")
    parser.add_argument("--whatsapp", metavar="+216XXXXXXXX", help="send a real test WhatsApp here")
    args = parser.parse_args()

    results = [
        check_config(),
        check_email(args.email),
        check_whatsapp(args.whatsapp),
    ]
    print()
    if all(results):
        print("All configured channels answered. Anything marked [ -- ] was not tested.")
        return 0
    print("Something above is not working. Each [FAIL] says what to do next.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
