"""Self-service subscription: create a NEW customer from the few things they know.

HOW THIS DIFFERS FROM portal_auth.signup_client
-----------------------------------------------
``signup_client`` CLAIMS a login for a line that already exists. It deliberately
creates no telecom data, because the subscriber already has some.

This is the other half, and it did not exist: somebody with no line at all could
not become a customer through the portal. It creates the line, and it asks for
only the four things a person actually knows about themselves -- their name,
their CIN, a phone to reach them on, and where they live. Everything a telecom
account needs beyond that (an MSISDN, a plan, a starting balance, an identity
verifier) is DERIVED here, because a person signing up cannot be expected to
choose an offer before they have an account, and asking them to invent a balance
is absurd.

THE DEFAULTS, AND WHY THESE ONES
--------------------------------
Prepaid TRANKIL with a small welcome credit. Prepaid because it carries no credit
risk and needs no billing cycle, contract or payment terms to be agreed at
signup; TRANKIL because it is the catalogue's entry prepaid plan. The welcome
credit exists so the account is immediately USABLE: a new customer who calls the
assistant on day one can ask about their balance and hear a real number instead
of a zero that looks like a broken account.

WHAT IS NOT DONE HERE
---------------------
No GLPI user is provisioned. Ticketing resolves the requester lazily on the first
ticket (see mirror.read_glpi_user_id), so forcing it now would put a third-party
outage between a person and their account for no benefit.
"""
from __future__ import annotations

import re
import secrets
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from business_api.infrastructure.auth import cin, passwords
from business_api.portal_auth import MIN_PASSWORD_LENGTH, AuthError
from persistence.models.auth import CustomerCredential
from persistence.models.crm import Customer, Subscription
from persistence.models.ocs import BalanceAccount
from persistence.models.portal_identity import PortalAccount
from persistence.models.reference import GeoArea

# --- what a brand-new account starts with ----------------------------------- #
DEFAULT_PLAN_TYPE = "PREPAID"
DEFAULT_PLAN_CODE = "TRANKIL"
DEFAULT_SEGMENT = "prepaid_trankil"
WELCOME_CREDIT_TND = 5.000
WELCOME_DATA_MB = 500
# Days before the welcome credit expires. Long enough that a new customer is not
# punished for taking a week to try the service.
WELCOME_VALIDITY_DAYS = 30

SUPPORTED_LANGUAGES = ("fr", "ar", "en")
DEFAULT_LANGUAGE = "fr"

# Tunisian mobile numbers are +216 followed by 8 digits opening with 2, 4, 5 or 9.
# Self-registered lines are minted in the 5x range so they are distinguishable
# from the seeded pilot lines without being invalid.
_MSISDN_PREFIX = "+2165"
_MSISDN_BODY_DIGITS = 7
_MSISDN_ATTEMPTS = 20

_CIN_DIGITS = 8
_NAME_MAX = 100


def _clean(value: str | None) -> str:
    return " ".join((value or "").split())


def normalize_msisdn(value: str | None) -> str:
    """E.164-ish normalisation: keep digits and a leading +, nothing else."""
    raw = _clean(value)
    return "".join(char for char in raw if char.isdigit() or char == "+")


def normalize_language(value: str | None) -> str:
    code = str(value or "").strip().lower().replace("_", "-").split("-")[0]
    return code if code in SUPPORTED_LANGUAGES else DEFAULT_LANGUAGE


def cities(session: Session) -> list[dict]:
    """The governorates a new customer may choose from, for the signup dropdown.

    Governorates only, not delegations: a person registering knows which
    governorate they live in, and a 46-entry delegation list asks them to be
    precise about something the account does not need.
    """
    rows = session.scalars(
        select(GeoArea)
        .where(GeoArea.area_type == "governorate", GeoArea.active.is_(True))
        .order_by(GeoArea.name_fr)
    )
    return [
        {
            "code": row.area_code,
            "name_fr": row.name_fr,
            "name_ar": row.name_ar or row.name_fr,
            "name_en": row.name_en or row.name_fr,
        }
        for row in rows
    ]


def _allocate_msisdn(session: Session) -> str:
    """A free Tunisian mobile number. Raises when the range is exhausted.

    Random rather than sequential, and re-checked against the unique index on
    every attempt: two people registering in the same second must not be handed
    the same line, and a predictable next-number scheme would let anyone enumerate
    who registered when.
    """
    for _ in range(_MSISDN_ATTEMPTS):
        body = "".join(secrets.choice("0123456789") for _ in range(_MSISDN_BODY_DIGITS))
        candidate = f"{_MSISDN_PREFIX}{body}"
        if session.scalar(select(Subscription).where(Subscription.msisdn == candidate)) is None:
            return candidate
    raise AuthError("registration_failed", "Could not allocate a phone number. Please retry.")


def _validate(
    *, first_name: str, last_name: str, national_id: str, contact_number: str,
    city_code: str, email: str, password: str, session: Session,
) -> dict:
    """Normalise and check every field. Raises AuthError with a caller-facing message."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise AuthError(
            "weak_password",
            f"Choose a password of at least {MIN_PASSWORD_LENGTH} characters.",
        )

    first = _clean(first_name)[:_NAME_MAX]
    last = _clean(last_name)[:_NAME_MAX]
    if not first or not last:
        raise AuthError("invalid_name", "Please give your first and last name.")

    digits = "".join(char for char in _clean(national_id) if char.isdigit())
    if len(digits) != _CIN_DIGITS:
        raise AuthError("invalid_cin", f"A CIN has {_CIN_DIGITS} digits.")

    phone = normalize_msisdn(contact_number)
    if not re.fullmatch(r"\+?\d{8,15}", phone):
        raise AuthError("invalid_phone", "Give a reachable phone number.")
    if not phone.startswith("+"):
        phone = f"+216{phone.lstrip('0')}" if not phone.startswith("216") else f"+{phone}"

    mail = _clean(email).lower()
    if "@" not in mail or mail.startswith("@") or mail.endswith("@"):
        raise AuthError("invalid_email", "Give a valid email address.")

    area = session.scalar(
        select(GeoArea).where(
            GeoArea.area_code == _clean(city_code),
            GeoArea.area_type == "governorate",
            GeoArea.active.is_(True),
        )
    )
    if area is None:
        raise AuthError("invalid_city", "Choose your governorate from the list.")

    return {
        "first_name": first, "last_name": last, "national_id": digits,
        "contact_number": phone, "email": mail, "area": area,
    }


def register_new_client(
    session: Session,
    *,
    first_name: str,
    last_name: str,
    national_id: str,
    contact_number: str,
    city_code: str,
    email: str,
    password: str,
    preferred_language: str = DEFAULT_LANGUAGE,
) -> PortalAccount:
    """Create a customer, a line, a starting balance and a portal login. Atomic.

    Duplicates are refused BY FIELD rather than with one generic message, unlike
    signup_client. The reasoning differs: signup_client is an oracle risk because
    it answers questions about people who already exist, whereas here a person is
    telling us about themselves and needs to know WHICH field to correct. Telling
    somebody "that email is already registered" is how they remember they have an
    account; a generic failure just makes them try again with the same values.
    """
    fields = _validate(
        first_name=first_name, last_name=last_name, national_id=national_id,
        contact_number=contact_number, city_code=city_code, email=email,
        password=password, session=session,
    )

    if session.scalar(select(Customer).where(Customer.email == fields["email"])):
        raise AuthError("email_taken", "That email already has an account. Try signing in.")
    if session.scalar(select(PortalAccount).where(PortalAccount.email == fields["email"])):
        raise AuthError("email_taken", "That email already has an account. Try signing in.")
    if session.scalar(select(Customer).where(Customer.national_id == fields["national_id"])):
        raise AuthError("cin_taken", "That CIN already has an account. Try signing in.")

    language = normalize_language(preferred_language)
    area = fields["area"]
    today = date.today()

    customer = Customer(
        national_id=fields["national_id"],
        first_name=fields["first_name"],
        last_name=fields["last_name"],
        email=fields["email"],
        contact_number=fields["contact_number"],
        preferred_language=language,
        segment=DEFAULT_SEGMENT,
        vip_flag=False,
        fraud_suspected=False,
        city=area.name_fr,
        region=area.name_fr,
        status="active",
    )
    session.add(customer)
    session.flush()  # customer.id is needed for the CIN verifier below

    subscription = Subscription(
        customer=customer,
        msisdn=_allocate_msisdn(session),
        plan_type=DEFAULT_PLAN_TYPE,
        plan_code=DEFAULT_PLAN_CODE,
        status="ACTIVE",
        roaming_enabled=False,
        activation_date=today,
    )
    session.add(subscription)

    expiry = date.fromordinal(today.toordinal() + WELCOME_VALIDITY_DAYS)
    session.add_all([
        BalanceAccount(
            subscription=subscription, customer=customer, balance_type="main",
            balance_value=WELCOME_CREDIT_TND, balance_unit="TND",
            expiry_date=expiry, status="active",
        ),
        BalanceAccount(
            subscription=subscription, customer=customer, balance_type="data",
            balance_value=WELCOME_DATA_MB, balance_unit="MB",
            expiry_date=expiry, status="active",
        ),
    ])

    # The SAME verifier the voice channel checks. Without it the assistant could
    # never confirm this caller's identity, so every sensitive tool would refuse
    # them -- an account that exists but cannot be acted on.
    session.add(
        CustomerCredential(
            customer_id=customer.id,
            verifier_type="cin_last4",
            verifier_digest=cin.digest(str(customer.id), fields["national_id"][-4:]),
            key_version=1,
            active=True,
        )
    )

    algorithm, params, encoded = passwords.hash_password(password)
    account = PortalAccount(
        kind="client",
        email=fields["email"],
        password_hash=encoded,
        password_algo=algorithm,
        password_params=params,
        role="client",
        customer_id=customer.id,
        is_active=True,
        password_changed_at=datetime.now(UTC),
    )
    session.add(account)
    session.commit()
    return account
