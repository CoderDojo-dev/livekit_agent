"""Channel adapters (live-only). Twilio REST SMS/WhatsApp + stdlib SMTP email.
No mock fallback: unconfigured or failed channels raise ChannelUnavailable.
Every channel is independent — Twilio can be live while SMTP is not configured, and vice-versa.
"""
from __future__ import annotations

import asyncio
import logging
import os
import smtplib
import uuid
from email.message import EmailMessage
from typing import NamedTuple, Protocol

import httpx

from pii_shield import PiiMasker

logger = logging.getLogger(__name__)
_masker = PiiMasker()


class ChannelUnavailable(Exception):
    """Raised when a channel is not configured or its provider rejects the send."""


class SendResult(NamedTuple):
    """What a channel actually achieved, as opposed to what it hoped for.

    ``status`` is the vocabulary of billing.notifications: "sent" or "queued".
    A failure is an exception, never a SendResult.

    The distinction is not pedantry. TwilioChannel used to return only a message
    id and the service recorded "sent", because the HTTP call had returned 2xx.
    But Twilio answers 201 Created with status "queued": that is ACCEPTANCE, and
    delivery is decided later, asynchronously, on a result we never see. The two
    logs disagreed in exactly the way that matters - at 22:15:44 on 23 Aug this
    platform recorded a WhatsApp message as "sent" while Twilio's own log
    recorded the same message failed with error 63015, recipient not joined to
    the sandbox. Nothing arrived, and the console said it had.

    So a channel now says which of the two it knows. SMTP genuinely hands the
    message to a relay that accepted it; Twilio genuinely does not know yet.
    """

    reference: str
    status: str = "sent"


class NotificationChannel(Protocol):
    name: str
    configured: bool

    async def send(self, to: str, body: str) -> SendResult: ...


# Twilio REST root, deliberately not an f-string: a transport that doubles braces would turn
# a valid URL into a literal-brace string and urlparse would report an empty scheme.
_TWILIO_API_ROOT = "https://api.twilio.com/2010-04-01/Accounts/"

# Cap chosen to fit billing.notifications.failure_reason (String(200)) with room
# for the "Twilio NNNNN: " prefix, so the reason is stored whole rather than
# arriving pre-truncated at the database.
_REASON_MAX_CHARS = 180


class TwilioSendError(ChannelUnavailable):
    """A Twilio send that failed, carrying Twilio's own error code and message.

    Deliberately a ChannelUnavailable - "or its provider rejects the send" is
    already that exception's stated meaning, and the service layer stores
    ``str(exc)`` bare for it while wrapping anything else in a
    ``TypeName: message`` prefix. The reason column is 200 characters; a type
    name in front of it is 16 characters of Twilio's message thrown away.

    ``resp.raise_for_status()`` was what produced the failures recorded in
    billing.notifications as:

        HTTPStatusError: Client error '400 Bad Request' for url
        'https://api.twilio.com/.../Messages.json' For more information check:
        https://developer.mozi[truncated]

    Every one of those rows says a send failed and none of them says WHY. httpx
    builds that message from the status line alone; Twilio puts the part that
    matters - a numeric code such as 21608 "unverified number, trial accounts
    cannot send to unverified numbers", or 63016 "recipient has not opted in" -
    in the RESPONSE BODY, which raise_for_status discards. The generic half then
    ate the 200-character column, so even the URL was cut off mid-word.

    An operator reading the notification log has to be able to tell a
    misconfigured sender number from an unverified recipient from a rate limit
    without reproducing the send.
    """


def _twilio_reason(resp: httpx.Response) -> str:
    """Twilio's error code and message, or a usable fallback. Never raises."""
    try:
        payload = resp.json()
    except ValueError:
        payload = None
    if isinstance(payload, dict) and (payload.get("code") or payload.get("message")):
        code = payload.get("code")
        message = str(payload.get("message") or "").strip()
        label = f"Twilio {code}" if code else "Twilio"
        return f"{label}: {message}"[:_REASON_MAX_CHARS]
    # No JSON body: keep the status and whatever text there was, not the URL.
    text = " ".join((resp.text or "").split())
    return f"Twilio HTTP {resp.status_code}: {text}"[:_REASON_MAX_CHARS]


# Twilio message statuses that mean "accepted, outcome not yet known". Anything
# else from a create call is either already terminal or unknown to us, and an
# unknown status must not be optimistically read as a delivery.
_ACCEPTED_STATUSES = frozenset({"queued", "accepted", "scheduled", "sending"})
_DELIVERED_STATUSES = frozenset({"sent", "delivered"})


def _delivery_status(twilio_status: object) -> str:
    """Map Twilio's message status onto the billing.notifications vocabulary."""
    value = str(twilio_status or "").strip().lower()
    if value in _DELIVERED_STATUSES:
        return "sent"
    if value in _ACCEPTED_STATUSES:
        return "queued"
    # An unrecognised status is not a delivery. Saying "queued" leaves the row
    # honest and visible; saying "sent" would bury it among the successes.
    logger.warning("unmapped Twilio message status %r; recording as queued", twilio_status)
    return "queued"


def _messages_url(sid: str) -> str:
    """Twilio REST endpoint for sending messages: built once, tested directly, no literal
    braces allowed around it - a doubled brace becomes a literal character and urlparse then
    reports an empty scheme."""
    return _TWILIO_API_ROOT + sid + "/Messages.json"


def _account_url(sid: str) -> str:
    """Twilio REST endpoint for the account resource (credential probe)."""
    return _TWILIO_API_ROOT + sid + ".json"


class TwilioChannel:
    """SMS/WhatsApp via the Twilio REST API (no SDK dependency)."""

    def __init__(self, name: str, from_number: str) -> None:
        self.name = name
        self._from = from_number
        self._sid = os.getenv("TWILIO_ACCOUNT_SID", "")
        self._token = os.getenv("TWILIO_AUTH_TOKEN", "")

    @property
    def configured(self) -> bool:
        return bool(self._sid and self._token and self._from)

    @staticmethod
    def _address(number: str, prefix: str) -> str:
        """Twilio rejects a doubled channel prefix; the console shows numbers already prefixed."""
        clean = (number or "").strip()
        if clean.startswith("whatsapp:"):
            clean = clean[len("whatsapp:"):]
        return f"{prefix}{clean}"

    async def send(self, to: str, body: str) -> SendResult:
        prefix = "whatsapp:" if self.name == "whatsapp" else ""
        url = _messages_url(self._sid)
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(
                url, auth=(self._sid, self._token),
                data={"From": self._address(self._from, prefix),
                      "To": self._address(to, prefix), "Body": body},
            )
            if resp.is_error:
                raise TwilioSendError(_twilio_reason(resp))
            payload = resp.json()
            # Twilio's own word for what just happened, not our assumption about
            # it. A create call answers "queued"/"accepted"; "sent"/"delivered"
            # only ever arrive later, on a status callback this platform does not
            # yet receive. Recording acceptance AS acceptance is what stops the
            # console reporting a delivery that never happened.
            return SendResult(payload.get("sid", ""), _delivery_status(payload.get("status")))


class SmtpEmailChannel:
    """Email via SMTP (stdlib, run off the event loop)."""

    name = "email"

    def __init__(self) -> None:
        self._host = os.getenv("SMTP_HOST", "")
        self._port = int(os.getenv("SMTP_PORT", "587"))
        self._user = os.getenv("SMTP_USER", "")
        self._password = os.getenv("SMTP_PASSWORD", "")
        self._from = os.getenv("EMAIL_FROM", self._user)

    @property
    def configured(self) -> bool:
        return bool(self._host)

    def _send_sync(self, to: str, body: str) -> str:
        message = EmailMessage()
        message["From"] = self._from
        message["To"] = to
        message["Subject"] = "Tunisie Telecom"
        message.set_content(body)
        with smtplib.SMTP(self._host, self._port, timeout=10) as server:
            server.starttls()
            if self._user:
                server.login(self._user, self._password)
            server.send_message(message)
        return f"EMAIL-{uuid.uuid4().hex[:10].upper()}"

    async def send(self, to: str, body: str) -> SendResult:
        # "sent" is honest here: smtplib raises unless the relay ACCEPTED the
        # message for delivery, which is the whole of what this process can know.
        return SendResult(await asyncio.to_thread(self._send_sync, to, body))


# ---------------- configuration / factory ----------------
def _twilio_creds() -> bool:
    return bool(os.getenv("TWILIO_ACCOUNT_SID") and os.getenv("TWILIO_AUTH_TOKEN"))


def _sms_configured() -> bool:
    return bool(_twilio_creds() and os.getenv("TWILIO_SMS_FROM"))


def _whatsapp_configured() -> bool:
    return bool(_twilio_creds() and os.getenv("TWILIO_WHATSAPP_FROM"))


def _email_configured() -> bool:
    return bool(os.getenv("SMTP_HOST"))


def channel_status() -> dict[str, dict]:
    """Return the configured status of every channel (does NOT test the provider)."""
    status: dict[str, dict] = {}
    for name, label in (("sms", "SMS (Twilio)"), ("whatsapp", "WhatsApp (Twilio)"), ("email", "Email (SMTP)")):
        try:
            ch = _build_channel(name)
            status[name] = {"label": label, "configured": ch.configured, "name": ch.name}
        except ChannelUnavailable:
            status[name] = {"label": label, "configured": False}
    return status


def _build_channel(name: str) -> NotificationChannel:
    """Build (but do NOT test) a live channel or raise ChannelUnavailable."""
    if name in ("sms", "whatsapp"):
        sid = os.getenv("TWILIO_ACCOUNT_SID")
        if not sid:
            raise ChannelUnavailable("TWILIO_ACCOUNT_SID not set")
        from_field = "TWILIO_SMS_FROM" if name == "sms" else "TWILIO_WHATSAPP_FROM"
        from_number = os.getenv(from_field, "")
        ch: NotificationChannel = TwilioChannel(name, from_number)  # type: ignore[assignment]
        if not ch.configured:
            raise ChannelUnavailable(f"{from_field} not set")
        return ch
    if name == "email":
        host = os.getenv("SMTP_HOST")
        if not host:
            raise ChannelUnavailable("SMTP_HOST not set")
        ch2 = SmtpEmailChannel()
        if not ch2.configured:
            raise ChannelUnavailable("SMTP not fully configured")
        return ch2  # type: ignore[return-value]
    raise ChannelUnavailable(f"unknown channel {name!r}")


def get_channel(name: str) -> NotificationChannel:
    """Return a live channel adapter or raise ChannelUnavailable (no mock fallback)."""
    if name not in ("sms", "whatsapp", "email"):
        raise ChannelUnavailable(f"unknown channel {name!r}")
    return _build_channel(name)


async def verify_credentials() -> dict[str, dict]:
    """Actually ask each provider whether our credentials work.

    channel_status() only reports whether variables are set, which is why a wrong auth token
    looked healthy right up to the first live call.
    """
    report: dict[str, dict] = {}

    sid = os.getenv("TWILIO_ACCOUNT_SID", "")
    token = os.getenv("TWILIO_AUTH_TOKEN", "")
    if sid and token:
        url = _account_url(sid)
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(url, auth=(sid, token))
            report["twilio"] = {
                "ok": resp.status_code == 200,
                "status": resp.status_code,
                "account": resp.json().get("friendly_name", "") if resp.status_code == 200 else "",
            }
        except Exception as exc:
            report["twilio"] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    else:
        report["twilio"] = {"ok": False, "error": "TWILIO_ACCOUNT_SID / TWILIO_AUTH_TOKEN not set"}

    host = os.getenv("SMTP_HOST", "")
    if host:
        def _probe() -> dict:
            with smtplib.SMTP(host, int(os.getenv("SMTP_PORT", "587")), timeout=10) as server:
                server.starttls()
                user = os.getenv("SMTP_USER", "")
                if user:
                    server.login(user, os.getenv("SMTP_PASSWORD", ""))
            return {"ok": True}
        try:
            report["smtp"] = await asyncio.to_thread(_probe)
        except Exception as exc:
            report["smtp"] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    else:
        report["smtp"] = {"ok": False, "error": "SMTP_HOST not set"}

    return report
