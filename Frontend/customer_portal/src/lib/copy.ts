/**
 * lib/copy.ts — chapitre 55. Aucune chaine visible n'est ecrite dans un composant.
 *
 * That rule is what makes the portal translatable at all: every visible string in the product is
 * in this file, so the locale decks at the foot of it translate every screen at once. See the
 * LOCALISATION block below.
 */
import { usePreferences } from "@/lib/preferences";
import type { Locale } from "@/lib/i18n";
import { FR_DECK } from "@/lib/copy.fr";
import { AR_DECK } from "@/lib/copy.ar";

/** The one place the product name lives. Every wordmark, document title and
 *  metadata entry derives from this object — a rebrand is a one-line change. */
export const brand = {
  name: "Client Portal",
  /** Suffix for document titles. Every route head must derive from this. */
  titleSuffix: "Client Portal",
  tagline: "Voice support that respects your time.",
  version: "Version 1.0.0",
} as const;

/** Build a document title. Use this in every route head — never a literal. */
export const pageTitle = (section?: string) =>
  section ? `${section} - ${brand.titleSuffix}` : brand.titleSuffix;

/**
 * The ENGLISH deck, and the source of truth for the key set.
 *
 * Its type defines what every other locale may provide, so a typo in a translation is a compile
 * error rather than a silently untranslated string nobody notices for a release.
 */
const en = {
  brand: {
    name: brand.name,
    tagline: brand.tagline,
    version: brand.version,
  },
  shell: {
    search: "Search",
    notifications: "Notifications",
    notificationsEmpty: "Nothing new.",
    account: "Account",
    signOut: "Sign out",
    language: "Language",
    collapseRail: "Collapse navigation",
    expandRail: "Expand navigation",
    secure: "SECURE",
    // Labels name the destination, not the current state: the button is a
    // switch, so "Switch to light" is what a screen reader should announce.
    theme: { light: "Switch to light theme", dark: "Switch to dark theme" },
    menu: { profile: "Your profile", security: "Security" },
  },
  login: {
    title: brand.name,
    /* These two were written straight into login.tsx and signup.tsx, which is the one thing
       chapitre 55 forbids — and the consequence was exactly what the rule predicts: a French
       page with two English field labels on it. */
    emailLabel: "Email",
    passwordLabel: "Password",
    subtitle: "Sign in to your self-service portal.",
    submit: "Sign in",
    pending: "Signing in…",
    newHere: "No access yet? Open an account or claim your sign-in.",
    notice: {
      manual: "You are signed out.",
      expired: "Your session expired. Sign in again.",
      password: "Your password was changed. Sign in with the new one.",
      revoked: "All devices were signed out. Sign in again.",
    },
  },
  signup: {
    title: "Create your sign-in",
    subtitle: "A password keeps your data out of other people's hands.",
    passwordLabel: "Password (at least 10 characters)",
    confirmLabel: "Confirm password",
    cinLabel: "Last 4 digits of your CIN",
    phoneLabel: "Phone number on the account",
    mismatch: "Those two passwords are not the same.",
    submit: "Create my sign-in",
    pending: "Creating your sign-in…",
    haveOne: "Already have a sign-in? Use it here.",
  },
  account: {
    /* ONE page for both ways in. There used to be two near-identical forms --
       /signup (claim a login for a line you already have) and /register (become a
       customer) -- each asking for a CIN, a phone, an email and a password. From
       the outside that is the same form twice, and the login screen offered both
       links stacked on top of each other. */
    title: "Create your access",
    modeNew: "New customer",
    modeExisting: "Already have a line",
    subtitleNew: "Four details about you. We set up the line, the plan and your starting credit.",
    subtitleExisting: "You already have a line with us. Match it to a password you choose.",
    sectionYou: "About you",
    sectionReach: "Where to reach you",
    sectionAccess: "Your sign-in",
    lineLabel: "Your phone number with us",
    submitNew: "Open my account",
    submitExisting: "Create my sign-in",
    pendingNew: "Opening your account…",
    pendingExisting: "Creating your sign-in…",
    haveOne: "Already have a sign-in? Sign in.",
  },
  register: {
    title: "Open your account",
    subtitle: "Four details about you. We set up the line, the plan and your starting credit.",
    firstNameLabel: "First name",
    lastNameLabel: "Last name",
    cinLabel: "CIN (8 digits)",
    phoneLabel: "A phone number we can reach you on",
    cityLabel: "Governorate",
    cityPlaceholder: "Choose your governorate",
    emailLabel: "Email",
    passwordLabel: "Password (at least 10 characters)",
    confirmLabel: "Confirm password",
    mismatch: "Those two passwords are not the same.",
    submit: "Open my account",
    pending: "Opening your account…",
    citiesUnavailable: "The governorate list could not be loaded. Try again in a moment.",
    /* Said before they commit, not after: a person handing over their CIN is entitled to
       know what they get in return, and "what plan am I on" is the first thing they ask. */
    welcome:
      "You get a new prepaid line, the TRANKIL plan and a welcome credit, ready straight away.",
  },
  assistant: {
    title: "Private voice support, whenever you need it.",
    start: "Start conversation",
    end: "End",
    connecting: "Connecting…",
    enableAudio: "Enable assistant audio",
    assurance: {
      encrypted: "Encrypted end to end",
      audioOnly: "Audio only",
      noRecording: "Never recorded",
    },
    state: {
      disconnected: {
        label: "Ready when you are",
        detail: "Start a private conversation with the assistant.",
      },
      connecting: {
        label: "Opening a secure line",
        detail: "This usually takes a moment.",
      },
      preConnect: {
        label: "Getting your microphone ready",
        detail: "You can start speaking now.",
      },
      initializing: { label: "The assistant is joining", detail: "Almost there." },
      idle: { label: "Ready to listen", detail: "Speak whenever you are ready." },
      listening: { label: "Listening", detail: "Go ahead." },
      thinking: { label: "Working on it", detail: "Checking your account." },
      speaking: { label: "Speaking", detail: "You can interrupt at any time." },
      failed: {
        label: "Connection needs attention",
        detail: "End the conversation and try again.",
      },
    },
    stream: {
      heading: "LIVE CONVERSATION",
      assistant: "ASSISTANT",
      you: "YOU",
      willAppear: "Your conversation will appear here as you speak.",
      waiting: "Listening for the first words…",
      captionsOff: "Captions are off. Turn them on in Preferences to read along.",
    },
    controls: {
      mute: "Mute microphone",
      unmute: "Unmute microphone",
      /*
       * The call bar carried two controls — microphone and End — and nothing
       * else, so the two things a caller most often wants mid-conversation had
       * no answer anywhere on the screen: "stop the assistant talking over the
       * person next to me" and "let me read what it just said".
       *
       * Both of these are REAL: the speaker drives RoomAudioRenderer's `muted`
       * prop, and captions drive the same preference the Preferences screen
       * owns, which LiveStream already honours. Nothing here is a button that
       * does nothing.
       */
      speakerOff: "Mute the assistant's voice",
      speakerOn: "Unmute the assistant's voice",
      captionsOn: "Show captions",
      captionsOff: "Hide captions",
    },
    tools: {
      heading: "SERVICE ACTION",
      working: "Checking this for you…",
      done: "Completed",
      failed: "Did not complete",
      genericDone: "Checked something for you",
      genericFailed: "Could not finish that just now",
      nowWith: (persona: string) => `Now with ${persona}`,
    },
    summary: {
      heading: "CONVERSATION SUMMARY",
      /** Title of the centred dialog the summary now opens in. */
      title: "Conversation ended",
      subtitle: "Here is what just happened.",
      dismiss: "Done",
      duration: "DURATION",
      turns: "TURNS",
      ended: "Conversation ended.",
      turnsPending: "Saving…",
      savedNote: "A written record of this conversation appears in your activity shortly.",
      resume: "Resume",
    },
    errors: {
      generic: "We could not open the line. Try again in a moment.",
      microphone: "We need access to your microphone to start a conversation.",
      timeout: "The assistant did not join in time. Try again.",
    },
  },
  personas: {
    // Keys are conversation.turns.active_agent values produced by the worker
    // (type(self).__name__ on each agent class, verified in apps/agent-worker).
    // Unknown keys fall back — a raw identifier must never reach the screen.
    fallback: "Assistant",
    TriageAgent: "Assistant",
    BillingAgent: "Billing support",
    TechnicalAgent: "Technical support",
    ManagerAgent: "Specialist",
    AccountServicesAgent: "Account support",
  },
  activity: {
    heroLabel: "LAST CONVERSATION",
    when: "When",
    open: "Open conversation",
    tabs: {
      all: "All",
      conversations: "Conversations",
      requests: "Requests",
      callbacks: "Callbacks",
      secondary: {
        calls: "Calls",
        messages: "Messages",
      },
    },
    search: "Search activity",
    duration: "duration",
    turns: "turns",
    transcript: "TRANSCRIPT",
    callbackTime: "CALLBACK TIME",
    callbackWindow: "PREFERRED WINDOW",
    requestReference: "REFERENCE",
    requestCreated: "CREATED",
    requestUpdated: "UPDATED",
    requestPriority: "PRIORITY",
    requestCategory: "CATEGORY",
    cadence: {
      label: "CADENCE",
      /* Two modes, because the data has two shapes. Saying "over time" when the
         turns carried no timestamps would be a small lie on a small chart. */
      overTime: "Turn cadence over the conversation",
      inSequence: "Turn order (no timing recorded)",
      agent: "assistant",
      caller: "you",
      split: (agent: number, caller: number) => `${agent} assistant · ${caller} you`,
      describe: (turns: number, agent: number, caller: number) =>
        `${turns} turns: ${agent} from the assistant, ${caller} from you.`,
    },
  },
  requests: {
    heroLabel: "NEEDS YOUR ATTENTION",
    open: "Open request",
    tabs: { active: "Active", resolved: "Resolved", all: "All" },
    search: "Search requests",
    reference: "REFERENCE",
    created: "CREATED",
    updated: "UPDATED",
    priority: "PRIORITY",
    category: "CATEGORY",
    timeline: "TIMELINE",
    empty: {
      title: "No requests here",
      body: "No requests open. If something is wrong, ask the assistant and it can raise one for you.",
      action: "Show all requests",
    },
  },
  services: {
    plan: "YOUR PLAN",
    balances: "BALANCES",
    overAllowance: "You are over your monthly allowance.",
    renews: (date: string) => `Renews on ${date}`,
    activeSince: (date: string) => `Active since ${date}`,
    tiles: {
      credit: "Credit",
      lines: "Active lines",
      linesHint: (total: number) => `of ${total} total`,
      plan: "Plan",
    },
    expires: (on: string) => `expires ${on}`,
    recharges: "Top-ups",
    /** Chip beside a balance whose allowance runs out inside the week. */
    expiringSoon: "Expiring soon",
    balancesEmpty: {
      title: "No balances yet",
      body: "Balances appear here once your line is active. If you expect credit, ask the assistant to check the line.",
    },
    rechargesEmpty: {
      title: "No top-ups yet",
      body: "Top-ups you make by app, web, USSD, scratch card or at an agent appear here with any bonus credit.",
    },
    subscriptionsEmpty: {
      title: "No lines on this account",
      body: "If you have a line that is missing here, open a request and we will connect it to your account.",
    },
  },
  billing: {
    amountDue: "AMOUNT DUE",
    invoices: "INVOICES",
    bonus: (n: string) => `Plus ${n} bonus`,
    total: "TOTAL",
    issued: "ISSUED",
    due: "DUE",
    /* The three tiles that qualify the amount due. Every one of them is a
       figure the /me/billing payload already carried and the screen threw
       away - a card with one number on it and a third of the page empty under
       it was a layout problem caused by unused data, not by spacing. */
    invoiceCount: "INVOICES",
    invoiceCountHint: (paid: number) => `${paid} settled`,
    lastPayment: "LAST PAYMENT",
    nextDue: "NEXT DUE",
    nextDueNone: "Nothing scheduled",
    noPaymentYet: "None yet",
    settled: "Settled",
    outstandingOf: (paid: string, total: string) => `${paid} of ${total} settled`,
    plan: "PAYMENT PLAN",
    planRemaining: (count: number, amount: string) =>
      count === 1 ? `1 installment left, ${amount}` : `${count} installments left, ${amount}`,
    planNext: (when: string, amount: string) => `Next ${amount} on ${when}`,
    planComplete: "Fully settled",
    /* A plan granted before the schedule existed has no dates. Saying "nothing left" there
       would tell someone mid-plan that they owe nothing, so the screen says what it can see. */
    planNoSchedule:
      "We cannot show the individual due dates for this plan. Contact us and a colleague will confirm them.",
    planInstallment: (n: number, total: number) => `${n} of ${total}`,
    disputes: "CLAIMS",
    disputesNote: "Claims you have raised about a charge or an invoice.",
    disputeDue: (when: string) => `Answer due ${when}`,
    disputeAbout: (invoice: string) => `About ${invoice}`,
    noDisputes: {
      title: "No claims",
      body: "If a charge looks wrong, ask the assistant to raise a claim and it will appear here with its reference.",
    },
    payments: "PAYMENTS",
    paymentsNote: "The most recent payments we have recorded against your account.",
    noPayments: {
      title: "No payments recorded",
      body: "Payments settled against your invoices appear here with the method used.",
    },
    noInvoices: {
      title: "No invoices yet",
      body: "Postpaid invoices appear here after your first billing cycle.",
    },
    prepaidPointer: "Your prepaid credit, bundles and top-ups live in Services.",
    prepaidPointerAction: "Open Services",
  },
  help: {
    browse: "BROWSE BY TOPIC",
    stillStuck: "STILL NEED HELP?",
    contactBody:
      "The assistant can answer most questions instantly, and hand you to a specialist when it cannot.",
    talkToAssistant: "Talk to the assistant",
    openRequest: "Open a request",
    faqHeading: "COMMON QUESTIONS",
    faqIntro: "The six things people ask before they call for the first time.",
    /*
     * Every answer below restates something the product already guarantees
     * elsewhere - about.dataBody, about.can, about.cannot,
     * preferences.agentLanguageNote, profile.locked. Nothing here is a new
     * promise, because a help page that invents behaviour is worse than a help
     * page that is missing.
     */
    faq: [
      {
        q: "Am I speaking to a real person?",
        a: "No. The assistant is automated. It says so at the start of every conversation, and it can pass you to a human specialist the moment you ask or the moment it cannot help.",
      },
      {
        q: "Is my voice recorded?",
        a: "No audio is ever stored. Your words are turned into text so the assistant can understand them, and a masked written record is kept so you and our advisors can refer back to it.",
      },
      {
        q: "Can it actually change things on my account?",
        a: "For a defined set of actions, yes — and it tells you what it is about to do before it does it. You can stop it at any point. It can never take a payment or change your password.",
      },
      {
        q: "What language will it speak?",
        a: "French, Arabic or English. Set the language new conversations open in under Preferences, and ask the assistant to switch at any point during a call — asking always wins.",
      },
      {
        q: "What if it gets something wrong?",
        a: "Ask it to pass you to a person, or open a request from this page. Everything the assistant did during your conversation is listed in Activity, so an advisor can see exactly what happened.",
      },
      {
        q: "Why can I not edit my details here?",
        a: "Your name, reference and addresses come from your account record and are read-only in the portal, so nothing can be changed by someone who reaches an unlocked screen. Ask the assistant if anything is wrong.",
      },
    ],
    quickHeading: "IN A HURRY?",
    topics: {
      plan: {
        title: "Plans and subscriptions",
        body: "See your current plan, switch options, and view add-ons.",
        action: "See your balances →",
      },
      bill: {
        title: "Invoices and payments",
        body: "View past invoices, download statements, and update payment details.",
        action: "View your invoices →",
      },
      request: {
        title: "Raise and track requests",
        body: "Check the status of any request you've raised or the assistant raised for you.",
        action: "See your tickets →",
      },
      security: {
        title: "Account security",
        body: "Manage sessions, passwords, and sign-in history.",
        action: "Check sessions →",
      },
      assistant: {
        title: "Use the assistant",
        body: "Start a voice call, check past conversations, and understand what the assistant can do.",
        action: "Start a call →",
      },
    },
  },
  profile: {
    navLabel: "Profile sections",
    /** Copies the customer reference to the clipboard. */
    copied: "Copied to your clipboard.",
    copyFailed: "Your browser would not let us copy that.",
    nav: {
      identity: "Identity",
      contact: "Contact",
      addresses: "Addresses",
      locale: "Language and region",
    },
    identity: "IDENTITY",
    contact: "CONTACT",
    addresses: "ADDRESSES",
    locale: "LANGUAGE AND REGION",
    changePhoto: "Change photo",
    remove: "Remove",
    edit: "Edit",
    copy: "Copy",
    locked: "This cannot be changed here. Ask the assistant if it is wrong.",
    reveal: "Reveal",
    hide: "Hide",
    billingAddress: "Billing address",
    serviceAddress: "Service address",
    sameAddress: "Service address is the same as billing address",
    unsaved: (n: number) => `${n} unsaved change${n === 1 ? "" : "s"}`,
    discard: "Discard",
    save: "Save changes",
    saved: "Profile updated",
    customerSince: (date: string) => `Customer since ${date}`,
    sessionsMoved: "Manage where you are signed in ->",
    fields: {
      fullName: "Full name",
      preferredName: "Preferred name",
      dateOfBirth: "Date of birth",
      reference: "Customer reference",
      email: "Email",
      phone: "Phone",
      language: "Portal display language",
      scopeNote:
        "These settings apply to this browser only. The language your assistant speaks follows your account and is set when you speak to us.",
      region: "Region",
      timeZone: "Time zone",
      dateFormat: "Date format",
      numberFormat: "Number format",
    },
  },
  preferences: {
    /** Names the section switcher for assistive technology. */
    navLabel: "Preference sections",
    nav: {
      appearance: "Appearance",
      voice: "Voice and audio",
      language: "Language",
      memory: "Assistant memory",
    },
    appearance: "APPEARANCE",
    voice: "VOICE AND AUDIO",
    language: "LANGUAGE",
    theme: "Theme",
    /*
     * KEYED BY THE STORED VALUE, never by the label.
     *
     * These three were arrays of English words, and the call site picked the selection with
     * `value === "Light"` against whatever the deck happened to say. The moment the deck was
     * translated the comparison stopped matching anything: in French every click on Theme,
     * Density and Text size resolved to the same branch, so nothing changed and the three
     * controls read as dead. French is the product default, so that was every customer.
     *
     * A label is copy; an identity is not. The shape below cannot drift again, because the key
     * IS the value written to storage and a translator only ever touches the right-hand side.
     */
    themes: { dark: "Dark", light: "Light" },
    density: "Density",
    densities: { comfortable: "Comfortable", compact: "Compact" },
    textSize: "Text size",
    textSizes: { default: "Default", large: "Large" },
    agentLanguage: "Preferred agent language",
    agentLanguageHint: "The language a new conversation opens in.",
    /*
     * The precedence is agent-worker's, not the portal's
     * (config/language_policy.resolve_session_language). Stating it here is the
     * difference between a setting the customer trusts and one they think is
     * broken the first time they ask the assistant to switch mid-call.
     */
    agentLanguageNote:
      "Asking the assistant to switch during a conversation always wins. Without a saved preference, conversations open in French.",
    agentLanguageOptions: {
      fr: "Français",
      ar: "العربية",
      en: "English",
    },
    agentLanguageSaving: "Saving…",
    agentLanguageSaved: (language: string) => `New conversations will open in ${language}.`,
    agentLanguageUnchanged: "Already your preferred language.",
    switches: {
      captions: {
        label: "Show captions by default",
        description: "Captions appear under the assistant while it speaks.",
      },
      reduceMotion: {
        label: "Reduce motion",
        description: "Slows the assistant visual and removes non-essential animation.",
      },
      backgroundAnimation: {
        label: "Animated background on the assistant screen",
        description:
          "The drifting field behind the orb. Turn it off and the assistant screen is plain black.",
      },
    },
    memory: "ASSISTANT MEMORY",
    memoryToggle: {
      label: "Let the assistant remember previous conversations",
      description: "So you do not have to explain the same thing twice when you contact us again.",
    },
    memoryRemembers: (count: number) =>
      count === 1
        ? "1 previous conversation is remembered."
        : `${count} previous conversations are remembered.`,
    memoryNothing: "Nothing is remembered yet.",
    memoryLast: (when: string) => `Last conversation ${when}.`,
    memoryOff: "Memory is off. Every conversation starts from nothing.",
    memoryResetTitle: "Start fresh",
    memoryResetDescription:
      "The assistant will begin your next conversation knowing nothing about the previous ones.",
    memoryResetAction: "Clear what the assistant remembers",
    memoryResetBusy: "Clearing…",
    memoryResetDone: "Cleared. Your next conversation starts fresh.",
    /*
     * The most important copy on this screen.
     *
     * Reset moves a watermark; it does not delete. Two things therefore survive it, and a
     * customer who is not told will read each of them as the button having failed:
     * their open requests and claims (which the assistant must still see — they are the
     * customer's file, not our recollection of them), and the recorded conversations
     * themselves (governed by consent and retention, not by a settings toggle).
     * Saying it plainly here is the difference between a privacy control someone trusts and
     * one they conclude is broken or dishonest.
     */
    memoryKeepsTitle: "What this does not change",
    memoryKeepsRequests: (count: number) =>
      count === 1
        ? "Your 1 open request stays visible to the assistant."
        : `Your ${count} open requests stay visible to the assistant.`,
    memoryKeepsClaims: (count: number) =>
      count === 1
        ? "Your 1 open claim stays visible to the assistant."
        : `Your ${count} open claims stay visible to the assistant.`,
    memoryKeepsNote:
      "Anything still open is part of your account, not part of what we remember about a conversation. Recorded conversations are kept under our retention policy and are not removed by this button.",
    reduceMotionNote:
      "Applies across the portal immediately, including the assistant visual. Your system setting still wins when it asks for reduced motion.",
    backgroundAnimationNote:
      "Only the backdrop. The orb itself keeps reacting to the conversation.",
  },
  security: {
    navLabel: "Security sections",
    nav: {
      signIn: "Sign-in",
      sessions: "Active sessions",
      activity: "Recent activity",
    },
    signIn: "SIGN-IN",
    sessions: "ACTIVE SESSIONS",
    activity: "RECENT ACTIVITY",
    password: "Password",
    changePassword: "Change password",
    currentPassword: "Current password",
    newPassword: "New password",
    passwordRule: "At least 10 characters. Changing it signs you out everywhere.",
    savePassword: "Change password",
    savingPassword: "Changing…",
    passwordChangedSignOut: "Password changed. Signing you out…",
    revokedSignOut: "Signing out every device…",
    revokedCount: (n: number) => `${n} session${n === 1 ? "" : "s"} signed out.`,
    lastChanged: (when: string) => `Last changed ${when}`,
    lastChangedNever: "Never changed",
    thisDevice: "This device",
    signOutAll: "Sign out of every device",
    signedIn: "Signed in",
    sessionsEmpty: "Only this device is signed in.",
  },
  about: {
    tagline: "Voice support that respects your time.",
    howHeading: "HOW THE ASSISTANT WORKS",
    canHeading: "WHAT IT CAN DO",
    cannotHeading: "WHAT IT CANNOT DO",
    dataHeading: "YOUR DATA",
    dataBody:
      "Your voice is never stored as audio. A masked, written record of each conversation is kept so you and our advisors can refer back to it. Nothing you say is used to train anyone else's assistant.",
    how: [
      {
        n: "01",
        t: "You speak",
        b: "Your voice is streamed over an encrypted connection. Nothing is recorded as audio.",
      },
      {
        n: "02",
        t: "It listens",
        b: "Your words are turned into text so the assistant can understand what you need.",
      },
      {
        n: "03",
        t: "It acts",
        b: "When it needs information from your account, it asks the system directly and shows you what it did.",
      },
      {
        n: "04",
        t: "You confirm",
        b: "Before anything changes, it tells you what it is about to do. You can stop it at any time.",
      },
    ],
    can: [
      "Look up your account",
      "Update your details",
      "Explain your invoices",
      "Open and track requests",
      "Schedule a callback",
      "Hand you to a specialist",
    ],
    cannot: [
      "Make payments on your behalf",
      "Access other customers' data",
      "Change your password",
      "Speak to anyone but you",
      "Record video or your screen",
      "Keep listening after you end a call",
    ],
    footer: ["Terms", "Privacy", "Accessibility"],
  },
  empty: {
    activityA: {
      title: "No activity yet",
      body: "No calls yet. Start one from the Assistant tab and it will appear here.",
      action: "Start your first conversation",
    },
    callbacks: {
      title: "No callbacks scheduled",
      body: "The assistant can arrange one at a time that suits you.",
    },
    notifications: {
      title: "No messages from us recently",
      body: "Alerts about your line appear here.",
    },
    filtered: {
      title: "Nothing matches",
      body: "Try a different search or clear the filters.",
      action: "Clear filters",
    },
    generic: "Nothing here yet.",
  },
  common: {
    back: "Back",
    tryAgain: "Try again",
    close: "Close",
    loading: "Loading",
    notApplicable: "\u2014",
    couldNotLoad: "We could not load this",
    pagination: "Pages",
    previous: "Previous page",
    next: "Next page",
    pageOf: (page: number, pages: number, total: number) =>
      `Page ${page} of ${pages} · ${total} item${total === 1 ? "" : "s"}`,
    shareOf: (value: number, of: number) => `${value} of ${of}`,
  },
  labels: {
    // conversation.call_sessions.final_disposition
    disposition: {
      resolved: "Resolved",
      escalated: "Passed to a specialist",
      dropped: "Disconnected",
      abandoned: "Ended early",
    },
    channel: { voice: "Voice", whatsapp: "WhatsApp", web: "Web", chat: "Chat" },
    // ticketing.tickets.status — five values (copy.requests.status had four)
    requestStatus: {
      open: "Received",
      in_progress: "In progress",
      pending: "Waiting on us",
      resolved: "Resolved",
      closed: "Closed",
    },
    requestCategory: {
      network_complaint: "Network",
      formal_complaint: "Formal complaint",
      technical: "Technical",
      billing: "Billing",
      other: "Other",
    },
    priority: { low: "Low", medium: "Medium", high: "High", urgent: "Urgent" },
    invoiceStatus: {
      draft: "Draft",
      issued: "Issued",
      paid: "Paid",
      partial: "Partly paid",
      overdue: "Overdue",
      disputed: "Disputed",
      void: "Cancelled",
    },
    /* billing.disputes CHECK constraints, in the customer's words. Never the raw code: a
       screen that shows "resolved_rejected" is showing a database value, not an answer. */
    disputeStatus: {
      open: "Received",
      under_review: "Being reviewed",
      awaiting_customer: "Waiting on you",
      resolved_accepted: "Upheld",
      resolved_rejected: "Not upheld",
      cancelled: "Withdrawn",
    },
    disputeReason: {
      amount_incorrect: "Amount looks wrong",
      service_not_rendered: "Service not provided",
      double_billing: "Billed twice",
      unrecognized_charge: "Unrecognised charge",
      payment_not_credited: "Payment not credited",
      other: "Other",
    },
    installmentStatus: {
      pending: "Due",
      paid: "Paid",
      partial: "Partly paid",
      overdue: "Overdue",
      cancelled: "Cancelled",
    },
    balanceType: { main: "Credit", data: "Data", voice: "Calls", sms: "Texts" },
    rechargeChannel: {
      app: "App",
      web: "Web",
      ussd: "USSD",
      scratch_card: "Scratch card",
      agent: "In store",
    },
    /* billing.recharges.status. The rows rendered the raw enum - "completed",
       lowercase, straight from the OCS - next to five labels that had all been
       translated. Truth in labelling is not optional on one column. */
    rechargeStatus: { pending: "Pending", completed: "Completed", failed: "Failed" },
    /* billing.payments.method and .status. Both columns are constrained enums
       in packages/persistence (method IN card|bank_transfer|wallet|voucher|cash,
       status IN pending|succeeded|failed|refunded) and both reach the portal as
       plain strings, so each map falls back to the raw value rather than
       rendering nothing for a value added later. */
    paymentMethod: {
      card: "Card",
      bank_transfer: "Bank transfer",
      wallet: "Wallet",
      voucher: "Voucher",
      cash: "Cash",
    },
    paymentStatus: {
      pending: "Pending",
      succeeded: "Paid",
      failed: "Failed",
      refunded: "Refunded",
    },
    notificationChannel: { sms: "Text message", whatsapp: "WhatsApp", email: "Email" },
    notificationStatus: { queued: "Queued", sent: "Sent", failed: "Not delivered" },
    callbackStatus: { pending: "Scheduled", completed: "Done", cancelled: "Cancelled" },
    speaker: { caller: "You", agent: "Assistant" },
  },
  notificationTemplates: {
    // Extend as templates appear; unknown codes fall back to genericMessage.
    invoice_ready: "Your invoice is ready",
    payment_received: "We received your payment",
    payment_failed: "A payment did not go through",
    plan_changed: "Your plan was changed",
    ticket_update: "An update on one of your requests",
    callback_scheduled: "We scheduled a call back",
  },
  notifications: {
    heading: "RECENT MESSAGES",
    /** Footer of the topbar tray. The tray holds twenty; Activity holds all. */
    seeAll: "See every message",
    genericMessage: "A message about your account",
    empty: "No messages from us recently. Alerts about your line appear here.",
  },
  errors: {
    notFoundTitle: "We could not find that page",
    notFoundBody: "The page may have moved, or the link may be out of date.",
    brokenTitle: "This page did not load",
    brokenBody: "Something went wrong on our side. Try again, or go back to the start.",
    goHome: "Go to the assistant",
    signedOut: "You have been signed out.",
    sessionExpired: "Your session has expired. Sign in again.",
  },
} as const;

/* =============================================================================================
 * LOCALISATION
 *
 * The portal writes no visible string in a component (chapitre 55), so translating this ONE file
 * translates the whole product — every screen, every empty state, every status label. That is why
 * the discipline was worth keeping.
 *
 * SHAPE. `en` above is the complete deck and the source of truth for the key set. `fr` and `ar`
 * below are DEEP PARTIALS of it, merged over the English at read time, so:
 *   - a missing key falls back rather than rendering blank or rendering its own name;
 *   - adding a translation is additive and cannot break a screen;
 *   - a key that does not exist in `en` is a compile error in the translation.
 *
 * THE FALLBACK CHAIN IS ar -> fr -> en, NOT ar -> en. French is the product's default language and
 * the language of the market; an Arabic-speaking customer in Tunisia who hits an untranslated
 * string is far better served by the French than by the English. English is the last resort, not
 * the second.
 * =========================================================================================== */

export type Deck = typeof en;

/*
 * The English deck is `as const`, so every string in it has a LITERAL type — `"Search"`, not
 * `string`. That is what makes `copy.labels.requestStatus[status]` index-safe, and it is worth
 * keeping, but it means a translation cannot be assigned to it: "Rechercher" is not "Search".
 *
 * `Widened` rebuilds a branch of the deck with its literals relaxed to `string`. `Translatable`
 * then makes objects deep-OPTIONAL (so a locale may translate a subtree and leave the rest) while
 * keeping arrays and functions WHOLE — a translated list is a whole list, because merge() replaces
 * arrays rather than merging them, and a half-specified array element would render `undefined`.
 */
type Widened<T> = T extends (...args: never[]) => unknown
  ? T
  : T extends readonly (infer Element)[]
    ? readonly Widened<Element>[]
    : T extends object
      ? { [K in keyof T]: Widened<T[K]> }
      : T extends string
        ? string
        : T;

type DeepPartial<T> = T extends (...args: never[]) => unknown
  ? T
  : T extends readonly unknown[]
    ? Widened<T>
    : T extends object
      ? { [K in keyof T]?: DeepPartial<T[K]> }
      : T extends string
        ? string
        : T;

/* Filled below. Kept as separate declarations so the decks read as decks rather than as one
   thousand-line literal. */
const fr: DeepPartial<Deck> = FR_DECK;
const ar: DeepPartial<Deck> = AR_DECK;

/**
 * Deep-merge an override over a base.
 *
 * Arrays and functions REPLACE rather than merge: a translated list is a whole list (the four
 * "how it works" steps are four different sentences, not four merged objects), and a formatter is
 * a unit of behaviour.
 */
function merge<T>(base: T, override: unknown): T {
  if (override === undefined || override === null) return base;
  if (
    typeof base !== "object" ||
    base === null ||
    Array.isArray(base) ||
    typeof base === "function" ||
    typeof override !== "object" ||
    Array.isArray(override) ||
    typeof override === "function"
  ) {
    return override as T;
  }
  const out: Record<string, unknown> = { ...(base as Record<string, unknown>) };
  for (const [key, value] of Object.entries(override as Record<string, unknown>)) {
    out[key] = merge((base as Record<string, unknown>)[key], value);
  }
  return out as T;
}

/* Merging 400 keys on every render would be wasteful and would also break referential equality
   for anything holding a sub-object, so each locale is built once. */
const DECKS = new Map<Locale, Deck>();

/** The deck for one locale. Safe to call anywhere, including outside React. */
export function copyFor(locale: Locale): Deck {
  const cached = DECKS.get(locale);
  if (cached) return cached;
  const french = merge(en, fr);
  const deck = locale === "en" ? en : locale === "fr" ? french : merge(french, ar);
  DECKS.set(locale, deck);
  return deck;
}

/**
 * The deck for the customer's chosen interface language.
 *
 * Name the result `copy` at the call site — `const copy = useCopy();` — and every existing
 * `copy.something` reference keeps working unchanged. That is deliberate: it is what let this
 * whole product become translatable without rewriting 350 call sites.
 */
export function useCopy(): Deck {
  return copyFor(usePreferences().locale);
}

/**
 * The English deck, for the handful of places that genuinely cannot use the hook — module-scope
 * constants and document <title> metadata evaluated before React runs.
 *
 * NOT a general-purpose export. Reaching for it inside a component is how a screen ends up
 * permanently English; use `useCopy()` there.
 */
export const copyEn = en;

/**
 * conversation.turns.active_agent -> customer wording.
 * Render rule: copy.personas[turn.agent ?? ""] ?? copy.personas.fallback.
 * A raw identifier such as billing_agent_v2 must never reach the screen.
 *
 * Takes the deck so the persona reads in the customer's language; falls back to English when a
 * caller has none to hand.
 */
export function personaLabel(agent: string | null | undefined, deck: Deck = en): string {
  return (deck.personas as Record<string, string>)[agent ?? ""] ?? deck.personas.fallback;
}
