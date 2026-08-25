"""Self-service registration: minimum input in, a usable account out.

The contract this pins is not "a row was inserted". It is that a person who
supplied only what they know about themselves ends up with an account the rest of
the platform can act on: a line the assistant can resolve them by, a balance that
is not zero, and an identity verifier without which every sensitive tool would
refuse them for the life of the account.
"""
from __future__ import annotations

import pytest
from business_api import onboarding
from business_api.portal_auth import AuthError

MINIMUM = {
    "first_name": "Amel",
    "last_name": "Trabelsi",
    "national_id": "90210347",
    "contact_number": "+21620000001",
    "city_code": "TN-12",
    "email": "amel.trabelsi@example.tn",
    "password": "a-long-enough-password",
}


@pytest.fixture(autouse=True)
def _cin_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """cin.digest() needs a key. api_client sets one; these tests bypass it."""
    monkeypatch.setenv("AUTH_CIN_HMAC_KEY", "t" * 48)


def _register(db_session, **overrides):
    return onboarding.register_new_client(db_session, **{**MINIMUM, **overrides})


def test_normalisation_is_forgiving_about_shape_not_about_content():
    assert onboarding.normalize_msisdn("  +216 26 07 82 77 ") == "+21626078277"
    assert onboarding.normalize_msisdn("(216) 26-078-277") == "21626078277"
    # Language: a locale suffix is still that language; anything unknown is French,
    # which is the platform default and NOT English.
    for code in ("fr-FR", "FR", "fr_CA", " fr "):
        assert onboarding.normalize_language(code) == "fr"
    assert onboarding.normalize_language("ar-TN") == "ar"
    assert onboarding.normalize_language("de") == "fr"
    assert onboarding.normalize_language(None) == "fr"


def test_the_defaults_are_a_usable_account_not_an_empty_one():
    """A new customer who rings on day one must hear a real balance, not a zero
    that is indistinguishable from a broken account."""
    assert onboarding.WELCOME_CREDIT_TND > 0
    assert onboarding.WELCOME_DATA_MB > 0
    assert onboarding.DEFAULT_PLAN_TYPE == "PREPAID"
    assert onboarding.WELCOME_VALIDITY_DAYS >= 7


@pytest.mark.parametrize(
    "field,value,code",
    [
        ("password", "short", "weak_password"),
        ("first_name", "   ", "invalid_name"),
        ("last_name", "", "invalid_name"),
        ("national_id", "123", "invalid_cin"),
        ("national_id", "abcdefgh", "invalid_cin"),
        ("email", "not-an-email", "invalid_email"),
        ("contact_number", "abc", "invalid_phone"),
    ],
)
def test_each_bad_field_is_named_so_the_person_can_fix_it(db_session, field, value, code):
    """Deliberately NOT a single generic error, unlike signup_client.

    signup_client answers questions about people who ALREADY exist, so a specific
    message there is a subscriber-enumeration oracle. Here the person is telling
    us about themselves, and "we could not match those details" would leave them
    retyping the same values forever.
    """
    with pytest.raises(AuthError) as caught:
        _register(db_session, **{field: value})
    assert caught.value.code == code


def test_an_unknown_city_is_refused(db_session):
    with pytest.raises(AuthError) as caught:
        _register(db_session, city_code="TN-NOWHERE")
    assert caught.value.code == "invalid_city"


def test_a_delegation_is_not_a_governorate(db_session):
    """The dropdown offers governorates; a delegation code must not slip through."""
    with pytest.raises(AuthError) as caught:
        _register(db_session, city_code="TN-12-ARIANA-VILLE")
    assert caught.value.code == "invalid_city"


def test_registration_creates_everything_the_platform_needs(db_session):
    account = _register(db_session)

    from persistence.models.auth import CustomerCredential
    from persistence.models.crm import Customer, Subscription
    from persistence.models.ocs import BalanceAccount

    customer = db_session.get(Customer, account.customer_id)
    assert customer is not None
    assert customer.city, "the chosen governorate must be stored, not discarded"
    assert customer.preferred_language == "fr"

    subscription = db_session.query(Subscription).filter_by(customer_id=customer.id).one()
    assert subscription.msisdn.startswith("+216"), "a real Tunisian line, allocated for them"
    assert subscription.plan_type == onboarding.DEFAULT_PLAN_TYPE
    assert subscription.status == "ACTIVE"

    balances = db_session.query(BalanceAccount).filter_by(customer_id=customer.id).all()
    assert {b.balance_type for b in balances} == {"main", "data"}
    assert all(float(b.balance_value) > 0 for b in balances)

    # Without this the assistant could never confirm who it is talking to, so every
    # sensitive tool would refuse this customer for the life of the account.
    verifier = db_session.query(CustomerCredential).filter_by(
        customer_id=customer.id, verifier_type="cin_last4"
    ).one()
    assert verifier.active is True


def test_the_allocated_line_is_unique(db_session):
    first = _register(db_session)
    second = _register(
        db_session, national_id="90210348", email="second@example.tn", first_name="Sonia"
    )

    from persistence.models.crm import Subscription

    lines = {
        db_session.query(Subscription).filter_by(customer_id=account.customer_id).one().msisdn
        for account in (first, second)
    }
    assert len(lines) == 2, "two registrations must never share a line"


def test_a_duplicate_cin_or_email_is_refused(db_session):
    _register(db_session)

    with pytest.raises(AuthError) as caught:
        _register(db_session, email="different@example.tn")
    assert caught.value.code == "cin_taken"

    with pytest.raises(AuthError) as caught:
        _register(db_session, national_id="90210349")
    assert caught.value.code == "email_taken"


def test_the_city_list_offers_governorates_only(db_session):
    listed = onboarding.cities(db_session)
    assert listed, "the signup dropdown cannot be empty"
    codes = {city["code"] for city in listed}
    assert "TN-12-ARIANA-VILLE" not in codes, "delegations are too fine-grained for signup"
    for city in listed:
        assert city["name_fr"] and city["name_ar"] and city["name_en"]
