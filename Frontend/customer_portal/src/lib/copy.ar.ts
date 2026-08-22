/**
 * lib/copy.ar.ts — the Arabic deck.
 *
 * A DEEP PARTIAL of the English deck in copy.ts, merged over the FRENCH one at read time. That
 * chain is deliberate: French is this product's default language and the language of its market,
 * so an Arabic-speaking customer who reaches a key nobody has translated yet gets the French
 * rather than the English. Every key added here is one fewer French fallback.
 *
 * Typed as `unknown` at the boundary and re-typed by copy.ts, so this file cannot import the deck
 * type and create a module cycle.
 */
export const AR_DECK = {
  shell: {
    search: "بحث",
    notifications: "الإشعارات",
    notificationsEmpty: "لا جديد.",
    account: "الحساب",
    signOut: "تسجيل الخروج",
    language: "اللغة",
    collapseRail: "طي شريط التنقل",
    expandRail: "توسيع شريط التنقل",
    secure: "آمن",
    menu: { profile: "ملفك الشخصي", security: "الأمان" },
  },
  login: {
    emailLabel: "البريد الإلكتروني",
    passwordLabel: "كلمة المرور",
  },
  common: {
    back: "رجوع",
    tryAgain: "إعادة المحاولة",
    close: "إغلاق",
    loading: "جارٍ التحميل",
    couldNotLoad: "تعذر تحميل هذا",
    pagination: "الصفحات",
    previous: "الصفحة السابقة",
    next: "الصفحة التالية",
  },
} as const;
