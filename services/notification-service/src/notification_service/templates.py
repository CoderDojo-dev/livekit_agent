"""Localized message templates (fr/ar/en). Written confirmations are in the caller's language."""
from __future__ import annotations

TEMPLATES: dict[str, dict[str, str]] = {
    "advisor_callback": {
        "fr": ("Escalade : {full_name} ({msisdn}) demande un rappel. "
               "Motif : {reason}. Domaine : {skill_tag}. Tunisie Telecom."),
        "ar": ("تصعيد: {full_name} ({msisdn}) يطلب معاودة الاتصال. "
               "السبب: {reason}. المجال: {skill_tag}. اتصالات تونس."),
        "en": ("Escalation: {full_name} ({msisdn}) requested a callback. "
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
}


def render(template: str, language: str, params: dict) -> str:
    """Render ``template`` in ``language`` (falling back to English) with ``params``."""
    by_language = TEMPLATES.get(template, {})
    text = by_language.get(language) or by_language.get("en") or ""
    try:
        return text.format(**params)
    except (KeyError, IndexError):
        return text