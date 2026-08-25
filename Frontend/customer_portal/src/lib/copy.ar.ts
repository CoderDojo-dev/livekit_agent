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
  account: {
    title: "أنشئ حسابك",
    modeNew: "عميل جديد",
    modeExisting: "لدي خط بالفعل",
    subtitleNew: "أربع معلومات عنك. نحن ننشئ الخط والباقة ورصيدك الأولي.",
    subtitleExisting: "لديك خط معنا بالفعل. اربطه بكلمة مرور تختارها.",
    sectionYou: "عنك",
    sectionReach: "كيف نتصل بك",
    sectionAccess: "بيانات الدخول",
    lineLabel: "رقمك لدينا",
    submitNew: "افتح حسابي",
    submitExisting: "أنشئ بيانات دخولي",
    pendingNew: "جارٍ فتح حسابك…",
    pendingExisting: "جارٍ إنشاء بيانات دخولك…",
    haveOne: "لديك حساب بالفعل؟ سجّل الدخول.",
  },
  register: {
    title: "افتح حسابك",
    subtitle: "أربع معلومات عنك. نحن ننشئ الخط والباقة ورصيدك الأولي.",
    firstNameLabel: "الاسم",
    lastNameLabel: "اللقب",
    cinLabel: "رقم بطاقة التعريف (8 أرقام)",
    phoneLabel: "رقم هاتف يمكننا الاتصال بك عليه",
    cityLabel: "الولاية",
    cityPlaceholder: "اختر ولايتك",
    emailLabel: "البريد الإلكتروني",
    passwordLabel: "كلمة المرور (10 أحرف على الأقل)",
    confirmLabel: "تأكيد كلمة المرور",
    mismatch: "كلمتا المرور غير متطابقتين.",
    submit: "افتح حسابي",
    pending: "جارٍ فتح حسابك…",
    citiesUnavailable: "تعذر تحميل قائمة الولايات. أعد المحاولة بعد قليل.",
    welcome: "تحصل على خط دفع مسبق جديد وباقة TRANKIL ورصيد ترحيبي جاهز للاستعمال فوراً.",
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
  preferences: {
    nav: {
      appearance: "المظهر",
      voice: "الصوت",
      language: "اللغة",
      memory: "ذاكرة المساعد",
    },
    memory: "ذاكرة المساعد",
    memoryToggle: {
      label: "السماح للمساعد بتذكر المحادثات السابقة",
      description: "حتى لا تضطر إلى شرح الأمر نفسه في كل مرة تتصل فينا.",
    },
    memoryRemembers: (count: number) =>
      count === 1 ? "تم تذكر محادثة سابقة واحدة." : `تم تذكر ${count} محادثات سابقة.`,
    memoryNothing: "لا شيء محفوظ بعد.",
    memoryLast: (when: string) => `آخر محادثة ${when}.`,
    memoryOff: "الذاكرة معطلة. كل محادثة تبدأ من الصفر.",
    memoryResetTitle: "البدء من جديد",
    memoryResetDescription: "سيبدأ المساعد محادثتك القادمة دون أي معرفة بالمحادثات السابقة.",
    memoryResetAction: "مسح ما يتذكره المساعد",
    memoryResetBusy: "جارٍ المسح…",
    memoryResetDone: "تم المسح. محادثتك القادمة تبدأ من الصفر.",
    memoryKeepsTitle: "ما لا يتغير",
    memoryKeepsRequests: (count: number) =>
      count === 1
        ? "يبقى طلبك المفتوح مرئيًا للمساعد."
        : `تبقى طلباتك المفتوحة (${count}) مرئية للمساعد.`,
    memoryKeepsClaims: (count: number) =>
      count === 1
        ? "تبقى شكواك المفتوحة مرئية للمساعد."
        : `تبقى شكاواك المفتوحة (${count}) مرئية للمساعد.`,
    memoryKeepsNote:
      "كل ما هو مفتوح يخص ملفك، لا ما نتذكره من محادثة. المحادثات المسجلة تُحفظ وفق سياسة الاحتفاظ ولا يحذفها هذا الزر.",
  },
} as const;
