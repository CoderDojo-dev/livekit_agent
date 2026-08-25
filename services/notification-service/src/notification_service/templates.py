"""Localized message templates (fr/ar/en). Written confirmations are in the caller's language."""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

TEMPLATES: dict[str, dict[str, str]] = {
    # The advisor's brief. It carries WHEN as well as who and why: an advisor who
    # knows a caller is waiting but not when they promised to ring is being asked
    # to go and look it up, on the one message whose whole purpose is that they
    # should not have to.
    "advisor_callback": {
        "fr": ("Rappel à effectuer {when} : {full_name} ({msisdn}). "
               "Motif : {reason}. Domaine : {skill_tag}. Tunisie Telecom."),
        "ar": ("مكالمة مطلوبة {when}: {full_name} ({msisdn}). "
               "السبب: {reason}. المجال: {skill_tag}. اتصالات تونس."),
        "en": ("Callback due {when}: {full_name} ({msisdn}). "
               "Reason: {reason}. Area: {skill_tag}. Tunisie Telecom."),
    },
    # --- money actions (UC-FAC-10) -------------------------------------------------------
    # Twilio and SMTP have been real since the service was written, and the catalog covered only
    # tickets and callbacks - so a caller could pay a bill, be granted a deferral or top up a line
    # and receive nothing in writing. A spoken reference on a voice call is not a receipt: the
    # caller cannot re-read it, and neither can the advisor they call back.
    "payment_confirmed": {
        "fr": ("Paiement de {amount} {currency} bien recu. Reference : {reference}. "
               "Merci de votre confiance. Tunisie Telecom."),
        "ar": ("تم استلام دفعة بقيمة {amount} {currency}. المرجع: {reference}. "
               "شكرا لثقتكم. اتصالات تونس."),
        "en": ("Payment of {amount} {currency} received. Reference: {reference}. "
               "Thank you for your trust. Tunisie Telecom."),
    },
    "deferral_granted": {
        "fr": ("Delai de paiement accorde : {days} jours supplementaires. "
               "Reference : {reference}. Tunisie Telecom."),
        "ar": ("تمت الموافقة على تأجيل الدفع: {days} أيام إضافية. "
               "المرجع: {reference}. اتصالات تونس."),
        "en": ("Payment deferral granted: {days} extra days. "
               "Reference: {reference}. Tunisie Telecom."),
    },
    "topup_confirmed": {
        "fr": ("Recharge de {amount} {currency} effectuee. Reference : {reference}. "
               "Tunisie Telecom."),
        "ar": ("تمت تعبئة رصيد بقيمة {amount} {currency}. المرجع: {reference}. اتصالات تونس."),
        "en": ("Top-up of {amount} {currency} completed. Reference: {reference}. "
               "Tunisie Telecom."),
    },
    "dispute_opened": {
        "fr": ("Votre reclamation est enregistree sous la reference {reference}. "
               "Suivez son avancement dans votre espace client. Tunisie Telecom."),
        "ar": ("تم تسجيل شكواكم تحت المرجع {reference}. "
               "تابعوا تقدمها في مساحة العميل. اتصالات تونس."),
        "en": ("Your claim is registered under reference {reference}. "
               "Follow its progress in your customer portal. Tunisie Telecom."),
    },
    "dispute_resolved": {
        "fr": ("Votre reclamation {reference} a ete traitee : {outcome}. "
               "Consultez votre espace client. Tunisie Telecom."),
        "ar": ("تمت معالجة شكواكم {reference}: {outcome}. "
               "يرجى مراجعة مساحة العميل. اتصالات تونس."),
        "en": ("Your claim {reference} has been reviewed: {outcome}. "
               "Check your customer portal. Tunisie Telecom."),
    },
    "line_activated": {
        "fr": ("Votre ligne {msisdn} est activee et prete a l'emploi. Tunisie Telecom."),
        "ar": ("تم تفعيل خطكم {msisdn} وهو جاهز للاستعمال. اتصالات تونس."),
        "en": ("Your line {msisdn} is now active and ready to use. Tunisie Telecom."),
    },
    "plan_changed": {
        "fr": ("Votre forfait est desormais {plan}. Reference : {reference}. Tunisie Telecom."),
        "ar": ("أصبح اشتراككم الآن {plan}. المرجع: {reference}. اتصالات تونس."),
        "en": ("Your plan is now {plan}. Reference: {reference}. Tunisie Telecom."),
    },
    "ticket_created": {
        "fr": "Votre demande a bien été enregistrée. Référence du ticket : {ticket_id}. Tunisie Telecom.",
        "ar": "تم تسجيل طلبك. رقم التذكرة: {ticket_id}. اتصالات تونس.",
        "en": "Your request has been logged. Ticket reference: {ticket_id}. Tunisie Telecom.",
    },
    "callback_scheduled": {
        "fr": "Nous vous rappellerons {when}. Merci de votre patience. Tunisie Telecom.",
        "ar": "سنعاود الاتصال بك {when}. شكرًا لصبرك. اتصالات تونس.",
        "en": "We will call you back {when}. Thank you for your patience. Tunisie Telecom.",
    },
    "ticket_resolved": {
        "fr": "Votre ticket {ticket_id} a été résolu. Merci de votre confiance. Tunisie Telecom.",
        "ar": "تم حل تذكرتك {ticket_id}. شكرا لثقتك. اتصالات تونس.",
        "en": "Your ticket {ticket_id} has been resolved. Thank you for your trust. Tunisie Telecom.",
    },
    "ticket_updated": {
        "fr": "Votre ticket {ticket_id} a été mis à jour. Consultez votre espace client. Tunisie Telecom.",
        "ar": "تم تحديث تذكرتك {ticket_id}. تحقق من مساحة العميل الخاصة بك. اتصالات تونس.",
        "en": "Your ticket {ticket_id} has been updated. Check your customer portal. Tunisie Telecom.",
    },
    # A resolved ticket is later CLOSED, and a ticket opened by mistake is withdrawn.
    # Both were silent: the lifecycle told the customer it had begun and never that it
    # had ended, which is the half that lets them stop waiting.
    "ticket_closed": {
        "fr": ("Votre ticket {ticket_id} est clôturé. Il reste consultable dans votre "
               "espace client. Tunisie Telecom."),
        "ar": ("تم إغلاق تذكرتك {ticket_id}. تبقى متاحة للاطلاع في مساحة العميل. "
               "اتصالات تونس."),
        "en": ("Your ticket {ticket_id} is now closed. It stays visible in your customer "
               "portal. Tunisie Telecom."),
    },
    "ticket_withdrawn": {
        "fr": ("Votre demande {ticket_id} a été annulée à votre demande. Aucune suite ne "
               "lui sera donnée. Tunisie Telecom."),
        "ar": ("تم إلغاء طلبك {ticket_id} بناءً على طلبك. لن تتم متابعته. اتصالات تونس."),
        "en": ("Your request {ticket_id} has been withdrawn at your request. No further "
               "action will be taken. Tunisie Telecom."),
    },
    # The caller agreed to speak to a human and the call is ending. Without this the
    # last thing that happens on the worst calls -- the ones that needed a person --
    # leaves nothing in writing at all.
    "escalation_acknowledged": {
        "fr": ("Votre demande a été transmise à un conseiller. Il vous rappellera sur ce "
               "numéro. Tunisie Telecom."),
        "ar": ("تمت إحالة طلبك إلى مستشار. سيعاود الاتصال بك على هذا الرقم. اتصالات تونس."),
        "en": ("Your request has been passed to an advisor. They will call you back on this "
               "number. Tunisie Telecom."),
    },
    # The same promise, made precisely. Used whenever the booking actually named an
    # advisor and a time -- which it always does, because reserve() assigns one --
    # so the caller is told WHO is calling and WHEN instead of "someone, sometime".
    # escalation_acknowledged above stays as the honest fallback for the case where
    # the queue could not confirm either.
    "escalation_scheduled": {
        "fr": ("Votre demande est transmise à {advisor}, qui vous rappellera {when} au "
               "{msisdn}. Objet : {reason}. Merci de votre appel. Tunisie Telecom."),
        "ar": ("تمت إحالة طلبك إلى {advisor}، وسيعاود الاتصال بك {when} على الرقم {msisdn}. "
               "الموضوع: {reason}. شكرًا لاتصالك. اتصالات تونس."),
        "en": ("Your request is with {advisor}, who will call you back {when} on {msisdn}. "
               "Subject: {reason}. Thank you for calling. Tunisie Telecom."),
    },
}


# Every notification carries its own subject line, in the caller's language.
#
# Before this, every email this platform has ever sent had the subject "Tunisie
# Telecom" -- a ticket confirmation, a resolved ticket, a booked callback and a
# payment receipt were indistinguishable in an inbox list, and the customer had to
# open each one to find out which was which. It is also a textbook spam signal: a
# stream of messages from a young domain, all with an identical subject and near
# identical bodies, is the exact shape a filter is trained to catch.
SUBJECTS: dict[str, dict[str, str]] = {
    "ticket_created": {
        "fr": "Votre demande {ticket_id} est enregistrée",
        "ar": "تم تسجيل طلبك {ticket_id}",
        "en": "Your request {ticket_id} has been logged",
    },
    "ticket_updated": {
        "fr": "Votre demande {ticket_id} a été mise à jour",
        "ar": "تم تحديث طلبك {ticket_id}",
        "en": "Your request {ticket_id} was updated",
    },
    "ticket_resolved": {
        "fr": "Votre demande {ticket_id} est résolue",
        "ar": "تم حل طلبك {ticket_id}",
        "en": "Your request {ticket_id} is resolved",
    },
    "ticket_closed": {
        "fr": "Votre demande {ticket_id} est clôturée",
        "ar": "تم إغلاق طلبك {ticket_id}",
        "en": "Your request {ticket_id} is closed",
    },
    "ticket_withdrawn": {
        "fr": "Votre demande {ticket_id} a été annulée",
        "ar": "تم إلغاء طلبك {ticket_id}",
        "en": "Your request {ticket_id} was withdrawn",
    },
    "callback_scheduled": {
        "fr": "Votre rappel est confirmé",
        "ar": "تم تأكيد موعد الاتصال بك",
        "en": "Your callback is confirmed",
    },
    "escalation_acknowledged": {
        "fr": "Un conseiller va vous rappeler",
        "ar": "سيعاود مستشار الاتصال بك",
        "en": "An advisor will call you back",
    },
    "escalation_scheduled": {
        "fr": "{advisor} vous rappelle {when}",
        "ar": "{advisor} سيعاود الاتصال بك {when}",
        "en": "{advisor} will call you {when}",
    },
    "advisor_callback": {
        "fr": "Rappel à effectuer : {full_name}",
        "ar": "مكالمة مطلوبة: {full_name}",
        "en": "Callback to make: {full_name}",
    },
    "payment_confirmed": {
        "fr": "Paiement reçu — reçu {reference}",
        "ar": "تم استلام الدفع — إيصال {reference}",
        "en": "Payment received — receipt {reference}",
    },
    "deferral_granted": {
        "fr": "Délai de paiement accordé",
        "ar": "تمت الموافقة على تأجيل الدفع",
        "en": "Payment deferral granted",
    },
    "topup_confirmed": {
        "fr": "Recharge effectuée — reçu {reference}",
        "ar": "تمت التعبئة — إيصال {reference}",
        "en": "Top-up completed — receipt {reference}",
    },
    "dispute_opened": {
        "fr": "Votre réclamation {reference} est enregistrée",
        "ar": "تم تسجيل شكواكم {reference}",
        "en": "Your claim {reference} is registered",
    },
    "dispute_resolved": {
        "fr": "Votre réclamation {reference} a été traitée",
        "ar": "تمت معالجة شكواكم {reference}",
        "en": "Your claim {reference} has been reviewed",
    },
    "line_activated": {
        "fr": "Votre ligne {msisdn} est activée",
        "ar": "تم تفعيل خطكم {msisdn}",
        "en": "Your line {msisdn} is active",
    },
    "plan_changed": {
        "fr": "Votre forfait a changé",
        "ar": "تم تغيير اشتراككم",
        "en": "Your plan has changed",
    },
}

# The platform's own default, and the language of the corpus, the personas and the
# call. NOT English: an unrecognised code used to fall through to the English deck,
# so a customer whose stored preference was "fr-FR" or "FR" -- an ordinary shape for
# a CRM import or a browser locale -- was written to in English. Nothing logged it,
# because as far as the code was concerned it had found a template.
DEFAULT_LANGUAGE = "fr"
SUPPORTED_LANGUAGES = ("fr", "ar", "en")


def normalize_language(language: str | None) -> str:
    """Reduce any locale-ish string to a language this deck actually speaks.

    "fr-FR", "FR", "fr_CA" and " fr " are all French. Anything unrecognised, empty
    or missing becomes the platform default rather than English.
    """
    code = str(language or "").strip().lower().replace("_", "-").split("-")[0]
    return code if code in SUPPORTED_LANGUAGES else DEFAULT_LANGUAGE


class _Blank(dict):
    """A mapping that answers every miss with an empty string.

    ``str.format`` raises KeyError on an unknown placeholder, and the old handler
    caught it and returned the template UNFORMATTED -- so a caller supplying no
    ticket_id received the literal text "Référence du ticket : {ticket_id}". A
    customer must never be shown the inside of a template. Blanking the unknown
    placeholder leaves a slightly clipped sentence, which is a far smaller failure
    than leaking a brace, and the missing value is logged for whoever forgot it.
    """

    def __missing__(self, key: str) -> str:
        logger.warning("template placeholder %r was not supplied; rendering it empty", key)
        return ""


def _fill(text: str, params: dict) -> str:
    """Substitute params, blanking any placeholder nobody supplied."""
    try:
        return text.format_map(_Blank(params or {}))
    except (IndexError, ValueError):
        # Positional or malformed braces: nothing safe to substitute, so send the
        # text as written rather than nothing at all.
        return text


def render(template: str, language: str, params: dict) -> str:
    """Render ``template``'s body in ``language`` (see normalize_language)."""
    by_language = TEMPLATES.get(template, {})
    code = normalize_language(language)
    text = by_language.get(code) or by_language.get(DEFAULT_LANGUAGE) or ""
    return _fill(text, params)


def subject(template: str, language: str, params: dict) -> str:
    """Subject line for ``template`` in ``language``.

    Falls back to the brand alone for a template with no subject declared, which is
    the old behaviour and is never wrong -- only uninformative.
    """
    by_language = SUBJECTS.get(template, {})
    code = normalize_language(language)
    line = by_language.get(code) or by_language.get(DEFAULT_LANGUAGE) or ""
    return f"{_fill(line, params)} — Tunisie Telecom" if line else "Tunisie Telecom"