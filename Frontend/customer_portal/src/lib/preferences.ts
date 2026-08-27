/**
 * lib/preferences.ts — presentation settings only.
 *
 * Nothing here is sent to a server, because no preferences table exists in
 * version_92 and inventing one would change backend behaviour. Every value is
 * a pure rendering choice applied as a data-attribute on <html>.
 *
 * The module is also the store: components read through usePreferences() so a
 * change made on the preferences screen reaches the shell, the assistant and
 * every other mounted surface without a reload.
 */
import { useSyncExternalStore } from "react";

export type Density = "comfortable" | "compact";
export type TextSize = "default" | "large";
export type PortalTheme = "dark" | "light";
/**
 * Duplicated rather than imported from i18n.ts: that module imports THIS one for the store, and a
 * cycle here would break the pre-paint script's key list. i18n.ts re-exports the same union as
 * `Locale`, and the two are kept in step by the `pick()` call in coerce() below.
 */
export type PortalLocale = "en" | "fr" | "ar";

export type PortalPreferences = {
  theme: PortalTheme;
  reduceMotion: boolean;
  density: Density;
  textSize: TextSize;
  captions: boolean;
  /**
   * The drifting constellation field behind the orb on /assistant. Off paints that screen flat
   * black instead.
   *
   * SEPARATE FROM reduceMotion ON PURPOSE. Reduce-motion is an accessibility answer and it is
   * deliberately blunt: it stills the whole portal and the system setting overrides it. This is a
   * taste answer for one decoration on one screen, chosen by people who want the rest of the
   * portal to keep moving. Folding the two together would mean the only way to get a quiet
   * assistant backdrop is to flatten every other screen too.
   */
  backgroundAnimation: boolean;
  /**
   * INTERFACE language. Presentation only: it never reaches a server, and it is NOT the language
   * the assistant speaks — that is crm.customers.preferred_language, set through
   * me.server.setPreferredLanguage and read by the agent-worker at session start. Arabic also
   * flips the document to RTL.
   */
  locale: PortalLocale;
};

export const DEFAULT_PREFERENCES: PortalPreferences = {
  theme: "dark",
  reduceMotion: false,
  density: "comfortable",
  textSize: "default",
  captions: true,
  backgroundAnimation: true,
  locale: "fr",
};

export const PREFERENCES_KEY = "portal_preferences";

/**
 * Pointer to whoever is signed in, written by the shell once the session resolves.
 *
 * PREFERENCES ARE PER ACCOUNT, not per browser. The store used to be a single key, which meant
 * two people sharing a machine — or one person testing two pilot logins, which is the normal case
 * here — inherited each other's language, theme and density. Signing in as somebody else and
 * finding the interface in their language is not a preference surviving; it is a preference
 * leaking.
 *
 * The pointer exists because of the PRE-PAINT SCRIPT. That script runs before any bundle, so it
 * cannot ask the router who is signed in; it can only read localStorage. So the shell writes the
 * account key here on every session, and the boot script reads this first and the account's own
 * bucket second. Two reads instead of one, and no flash of the wrong language.
 *
 * Scope, stated honestly: this is per account PER BROWSER. It is not a server-side profile and it
 * does not follow anyone to a second device. Making it do that needs a preferences table and an
 * endpoint on both front ends, which is a different change.
 */
export const ACTIVE_ACCOUNT_KEY = "portal_preferences_account";

/** Storage key for one account's bucket. Falls back to the shared key when nobody is known yet. */
function bucketKey(account: string | null): string {
  return account ? `${PREFERENCES_KEY}::${account}` : PREFERENCES_KEY;
}

function activeAccount(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem(ACTIVE_ACCOUNT_KEY);
  } catch {
    return null;
  }
}
// Written by the pre-rebrand release. Read so existing settings survive the
// key rename; writes go to PREFERENCES_KEY only and the legacy entry ages out.
const LEGACY_KEY = "nexus_portal_preferences";

/*
 * Storage is user-writable and survives deploys, so a value can be anything:
 * a stale enum from an older release, a hand-edited string, a whole different
 * shape. Every field is validated rather than spread, because an unrecognised
 * theme reaches <html data-theme="..."> and matches no stylesheet rule at all.
 */
function pick<T extends string>(value: unknown, allowed: readonly T[], fallback: T): T {
  return allowed.includes(value as T) ? (value as T) : fallback;
}

function coerce(raw: string | null): PortalPreferences {
  if (!raw) return DEFAULT_PREFERENCES;
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return DEFAULT_PREFERENCES;
  }
  if (typeof parsed !== "object" || parsed === null) return DEFAULT_PREFERENCES;
  const stored = parsed as Partial<Record<keyof PortalPreferences, unknown>>;
  return {
    theme: pick(stored.theme, ["dark", "light"] as const, DEFAULT_PREFERENCES.theme),
    reduceMotion:
      typeof stored.reduceMotion === "boolean"
        ? stored.reduceMotion
        : DEFAULT_PREFERENCES.reduceMotion,
    density: pick(stored.density, ["comfortable", "compact"] as const, DEFAULT_PREFERENCES.density),
    textSize: pick(stored.textSize, ["default", "large"] as const, DEFAULT_PREFERENCES.textSize),
    captions: typeof stored.captions === "boolean" ? stored.captions : DEFAULT_PREFERENCES.captions,
    backgroundAnimation:
      typeof stored.backgroundAnimation === "boolean"
        ? stored.backgroundAnimation
        : DEFAULT_PREFERENCES.backgroundAnimation,
    locale: pick(stored.locale, ["en", "fr", "ar"] as const, DEFAULT_PREFERENCES.locale),
  };
}

export function readPreferences(): PortalPreferences {
  if (typeof window === "undefined") return DEFAULT_PREFERENCES;
  try {
    // This account's bucket first; then the shared key, which is both the
    // pre-scoping storage and what an anonymous visitor writes to; then the
    // pre-rebrand key. Each fallback is a real migration path, so nobody's
    // settings are lost by the change - they are inherited once and then
    // written back into their own bucket on the next update.
    const account = activeAccount();
    return coerce(
      window.localStorage.getItem(bucketKey(account)) ??
        window.localStorage.getItem(PREFERENCES_KEY) ??
        window.localStorage.getItem(LEGACY_KEY),
    );
  } catch {
    return DEFAULT_PREFERENCES;
  }
}

export function writePreferences(next: PortalPreferences): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(bucketKey(activeAccount()), JSON.stringify(next));
  } catch {
    /* storage disabled — the session-scoped value still applies */
  }
  applyPreferences(next);
}

/** Single place that touches the document. Attributes only, never inline styles. */
export function applyPreferences(next: PortalPreferences): void {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  root.dataset["theme"] = next.theme;
  root.dataset["reduceMotion"] = String(next.reduceMotion);
  root.dataset["density"] = next.density;
  root.dataset["textSize"] = next.textSize;
  root.dataset["captions"] = String(next.captions);
  root.dataset["backgroundAnimation"] = String(next.backgroundAnimation);
  // `lang` drives hyphenation, quotation marks and screen-reader pronunciation; `dir` mirrors the
  // whole layout through the CSS logical properties the shell is built on.
  root.lang = next.locale;
  root.dir = next.locale === "ar" ? "rtl" : "ltr";
  // colorScheme drives the native form controls, the scrollbar and the OS focus ring.
  root.style.colorScheme = next.theme;
}

/*
 * The blocking <head> script. It has to be a string of plain ES5 because it
 * runs before the bundle, and it has to mirror applyPreferences exactly:
 * whatever it fails to set is a setting that silently reverts on reload.
 */
export const PREFERENCES_BOOT_SCRIPT = [
  "(function(){var d=document.documentElement,p=null;",
  // Read and parse in their own try: a corrupted entry must fall through to
  // the defaults, not abort the whole script and leave <html> bare.
  //
  // Three reads, in the same order and for the same reasons as
  // readPreferences() above: the signed-in account's own bucket, then the
  // shared key, then the pre-rebrand key. This mirror is the whole point of
  // the file - anything the script fails to read is a setting that flashes
  // wrong for one frame and then corrects itself.
  "try{var a=localStorage.getItem(" + JSON.stringify(ACTIVE_ACCOUNT_KEY) + ");",
  "var k=" + JSON.stringify(PREFERENCES_KEY) + ";",
  'var r=(a?localStorage.getItem(k+"::"+a):null)||localStorage.getItem(k)||',
  "localStorage.getItem(" + JSON.stringify(LEGACY_KEY) + ");if(r){p=JSON.parse(r);}}catch(e){}",
  'if(!p||typeof p!=="object"){p={};}',
  'try{d.dataset.theme=p.theme==="light"?"light":"dark";',
  'd.dataset.reduceMotion=p.reduceMotion===true?"true":"false";',
  'd.dataset.density=p.density==="compact"?"compact":"comfortable";',
  'd.dataset.textSize=p.textSize==="large"?"large":"default";',
  'd.dataset.captions=p.captions===false?"false":"true";',
  'd.dataset.backgroundAnimation=p.backgroundAnimation===false?"false":"true";',
  // Language and direction have to be set BEFORE first paint like everything else here: applying
  // dir from the bundle would render one frame of a left-to-right Arabic page and then flip it.
  // French is the product default, so an absent or unrecognised value lands on
  // "fr" here exactly as it does in coerce() above.
  'var l=p.locale;if(l!=="en"&&l!=="ar"){l="fr";}d.lang=l;d.dir=l==="ar"?"rtl":"ltr";',
  'd.style.colorScheme=p.theme==="light"?"light":"dark";}catch(e){}})();',
].join("");

/* -------------------------------------------------------------------------- *
 * Store. useSyncExternalStore rather than useState: the server render has no
 * localStorage, so a lazy useState initialiser hydrates from the wrong value
 * and the toggles render out of sync with the document.
 * -------------------------------------------------------------------------- */
let cache: PortalPreferences | null = null;
const listeners = new Set<() => void>();

function notify(): void {
  for (const listener of listeners) listener();
}

function clientSnapshot(): PortalPreferences {
  if (cache === null) cache = readPreferences();
  return cache;
}

function serverSnapshot(): PortalPreferences {
  return DEFAULT_PREFERENCES;
}

function onStorage(event: StorageEvent): void {
  // `null` is a whole-store clear. Otherwise: the shared key, or ANY account bucket — the key is
  // `portal_preferences::<account>` once somebody is signed in, and matching PREFERENCES_KEY
  // exactly meant a signed-in customer's second tab never heard about a change made in the first.
  if (event.key !== null && !event.key.startsWith(PREFERENCES_KEY)) return;
  cache = readPreferences();
  applyPreferences(cache);
  notify();
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  if (listeners.size === 1 && typeof window !== "undefined") {
    window.addEventListener("storage", onStorage);
  }
  return () => {
    listeners.delete(listener);
    if (listeners.size === 0 && typeof window !== "undefined") {
      window.removeEventListener("storage", onStorage);
    }
  };
}

/** Reactive read. Returns the defaults during SSR and the stored values after. */
export function usePreferences(): PortalPreferences {
  return useSyncExternalStore(subscribe, clientSnapshot, serverSnapshot);
}

/** Merge, persist, apply to the document, and wake every subscriber. */
export function updatePreferences(patch: Partial<PortalPreferences>): PortalPreferences {
  const next = { ...clientSnapshot(), ...patch };
  cache = next;
  writePreferences(next);
  notify();
  return next;
}

/**
 * Bind the store to a signed-in account.
 *
 * Called by the shell once the session resolves. Three things happen in order and the order
 * matters: the pointer is written so the PRE-PAINT SCRIPT can find this account's bucket on the
 * next load, the store re-reads from that bucket, and the document is restyled — so switching
 * accounts in one tab moves the whole interface to the new person's language and theme without a
 * reload, instead of leaving them in the previous person's.
 *
 * Passing `null` unbinds (sign-out), which drops back to the shared bucket.
 */
export function setActiveAccount(account: string | null): void {
  if (typeof window === "undefined") return;
  try {
    const current = window.localStorage.getItem(ACTIVE_ACCOUNT_KEY);
    if (current === (account ?? null)) return;
    if (account) window.localStorage.setItem(ACTIVE_ACCOUNT_KEY, account);
    else window.localStorage.removeItem(ACTIVE_ACCOUNT_KEY);
  } catch {
    /* storage disabled - the session-scoped value still applies */
  }
  syncPreferences();
}

/** Re-read storage into the store. Used once on mount as the boot fallback. */
export function syncPreferences(): void {
  const next = readPreferences();
  cache = next;
  applyPreferences(next);
  notify();
}
