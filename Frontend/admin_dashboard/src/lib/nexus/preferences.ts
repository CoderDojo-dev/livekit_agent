/**
 * lib/nexus/preferences.ts — presentation settings for the console.
 *
 * Ported deliberately from the customer portal's `lib/preferences.ts` rather than reinvented, so
 * the two frontends behave identically: same validation discipline, same pre-paint boot script,
 * same useSyncExternalStore store. Only the storage key and the setting list differ.
 *
 * Nothing here is sent to a server. Every value is a pure rendering choice applied as a
 * data-attribute on <html>, which is what keeps this a presentation change.
 */
import { useSyncExternalStore } from "react";

export type ConsoleTheme = "dark" | "light";
/** Duplicated rather than imported from i18n.ts: that module imports THIS one for the store, and
 *  a cycle here would break the pre-paint script's key list. i18n.ts re-exports the same union. */
export type ConsoleLocale = "en" | "fr" | "ar";
export type Density = "comfortable" | "compact";
export type TextSize = "default" | "large";

export type ConsolePreferences = {
  /** Dark is the product's native mode; light is the alternative, not the default. */
  theme: ConsoleTheme;
  /** Opt-in beyond the OS setting, for people whose OS preference is not set. */
  reduceMotion: boolean;
  /** Table row height. Compact fits roughly a third more rows on the same screen. */
  density: Density;
  textSize: TextSize;
  /** Reveals the `G O` style shortcut hints in the sidebar without hovering. */
  showShortcuts: boolean;
  /** Sidebar queue badges. Off stops the 60s poll entirely. */
  showNavCounts: boolean;
  /** Interface language. Arabic also flips the document to RTL. */
  locale: ConsoleLocale;
};

export const DEFAULT_PREFERENCES: ConsolePreferences = {
  theme: "dark",
  reduceMotion: false,
  density: "comfortable",
  textSize: "default",
  showShortcuts: false,
  showNavCounts: true,
  locale: "fr",
};

export const PREFERENCES_KEY = "admin_console_preferences";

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
export const ACTIVE_ACCOUNT_KEY = "admin_console_preferences_account";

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

/*
 * Storage is user-writable and survives deploys, so a value can be anything: a stale enum from an
 * older release, a hand-edited string, a whole different shape. Every field is validated rather
 * than spread, because an unrecognised theme reaches <html data-theme="..."> and matches no
 * stylesheet rule at all — which renders an unstyled, unreadable page.
 */
function pick<T extends string>(value: unknown, allowed: readonly T[], fallback: T): T {
  return allowed.includes(value as T) ? (value as T) : fallback;
}

function bool(value: unknown, fallback: boolean): boolean {
  return typeof value === "boolean" ? value : fallback;
}

function coerce(raw: string | null): ConsolePreferences {
  if (!raw) return DEFAULT_PREFERENCES;

  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return DEFAULT_PREFERENCES;
  }
  if (typeof parsed !== "object" || parsed === null) return DEFAULT_PREFERENCES;

  const stored = parsed as Partial<Record<keyof ConsolePreferences, unknown>>;
  return {
    theme: pick(stored.theme, ["dark", "light"] as const, DEFAULT_PREFERENCES.theme),
    reduceMotion: bool(stored.reduceMotion, DEFAULT_PREFERENCES.reduceMotion),
    density: pick(stored.density, ["comfortable", "compact"] as const, DEFAULT_PREFERENCES.density),
    textSize: pick(stored.textSize, ["default", "large"] as const, DEFAULT_PREFERENCES.textSize),
    showShortcuts: bool(stored.showShortcuts, DEFAULT_PREFERENCES.showShortcuts),
    showNavCounts: bool(stored.showNavCounts, DEFAULT_PREFERENCES.showNavCounts),
    locale: pick(stored.locale, ["en", "fr", "ar"] as const, DEFAULT_PREFERENCES.locale),
  };
}

export function readPreferences(): ConsolePreferences {
  if (typeof window === "undefined") return DEFAULT_PREFERENCES;
  try {
    // This account's bucket first, then the shared key - which is both the
    // pre-scoping storage and what the login screen writes to before anyone is
    // known. The fallback is a real migration path: existing settings are
    // inherited once and written back into the account's own bucket.
    const account = activeAccount();
    return coerce(
      window.localStorage.getItem(bucketKey(account)) ??
        window.localStorage.getItem(PREFERENCES_KEY),
    );
  } catch {
    return DEFAULT_PREFERENCES;
  }
}

export function writePreferences(next: ConsolePreferences): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(bucketKey(activeAccount()), JSON.stringify(next));
  } catch {
    /* storage disabled — the session-scoped value still applies */
  }
  applyPreferences(next);
}

/** Single place that touches the document. Attributes only, never inline styles. */
export function applyPreferences(next: ConsolePreferences): void {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  root.dataset["theme"] = next.theme;
  root.dataset["reduceMotion"] = String(next.reduceMotion);
  root.dataset["density"] = next.density;
  root.dataset["textSize"] = next.textSize;
  root.dataset["shortcuts"] = String(next.showShortcuts);
  // `color-scheme` drives form controls, scrollbars and the native focus ring.
  root.style.colorScheme = next.theme;
  // lang drives hyphenation, quotation marks and screen-reader pronunciation; dir mirrors the
  // whole layout through the CSS logical properties the shell is built on.
  root.lang = next.locale;
  root.dir = next.locale === "ar" ? "rtl" : "ltr";
}

/*
 * The blocking <head> script. Plain ES5, because it runs before the bundle, and it must mirror
 * applyPreferences exactly: whatever it fails to set is a setting that visibly reverts on reload.
 * This is what prevents a light-theme user seeing a black flash on every navigation.
 */
export const PREFERENCES_BOOT_SCRIPT = [
  "(function(){var d=document.documentElement,p=null;",
  // Read and parse in their own try: a corrupted entry must fall through to the defaults, not
  // abort the whole script and leave <html> bare.
  // Two reads, mirroring readPreferences() above: the signed-in account's own
  // bucket, then the shared key. The pointer exists precisely because this
  // script runs before any bundle and cannot ask the router who is signed in.
  "try{var a=localStorage.getItem(" + JSON.stringify(ACTIVE_ACCOUNT_KEY) + ");",
  "var k=" + JSON.stringify(PREFERENCES_KEY) + ";",
  'var r=(a?localStorage.getItem(k+"::"+a):null)||localStorage.getItem(k);',
  "if(r){p=JSON.parse(r);}}catch(e){}",
  'if(!p||typeof p!=="object"){p={};}',
  'try{var t=p.theme==="light"?"light":"dark";d.dataset.theme=t;d.style.colorScheme=t;',
  'd.dataset.reduceMotion=p.reduceMotion===true?"true":"false";',
  'd.dataset.density=p.density==="compact"?"compact":"comfortable";',
  'd.dataset.textSize=p.textSize==="large"?"large":"default";',
  'd.dataset.shortcuts=p.showShortcuts===true?"true":"false";',
  // Language and direction must be painted before first render too: hydrating LTR and flipping to
  // RTL one frame later visibly throws the whole layout across the screen.
  // French is the product default, so anything unrecognised lands on "fr" here
  // exactly as it does in coerce() above.
  'var l=p.locale==="en"||p.locale==="ar"?p.locale:"fr";d.lang=l;',
  'd.dir=l==="ar"?"rtl":"ltr";}catch(e){}})();',
].join("");

/* -------------------------------------------------------------------------- *
 * Store. useSyncExternalStore rather than useState: the server render has no
 * localStorage, so a lazy useState initialiser hydrates from the wrong value
 * and the toggles render out of sync with the document.
 * -------------------------------------------------------------------------- */

let cache: ConsolePreferences | null = null;
const listeners = new Set<() => void>();

function notify(): void {
  for (const listener of listeners) listener();
}

function clientSnapshot(): ConsolePreferences {
  if (cache === null) cache = readPreferences();
  return cache;
}

function serverSnapshot(): ConsolePreferences {
  return DEFAULT_PREFERENCES;
}

/** Keeps two open tabs in agreement. */
function onStorage(event: StorageEvent): void {
  if (event.key !== null && event.key !== PREFERENCES_KEY) return;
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

/** Reactive read. Returns the defaults during SSR and the stored values after hydration. */
export function usePreferences(): ConsolePreferences {
  return useSyncExternalStore(subscribe, clientSnapshot, serverSnapshot);
}

/** Merge, persist, apply to the document, and wake every subscriber. */
export function updatePreferences(patch: Partial<ConsolePreferences>): ConsolePreferences {
  const next = { ...clientSnapshot(), ...patch };
  cache = next;
  writePreferences(next);
  notify();
  return next;
}

/**
 * Bind the store to a signed-in account.
 *
 * Called by the shell once the session resolves. The pointer is written first so the pre-paint
 * script can find this account's bucket on the NEXT load, then the store re-reads and the
 * document is restyled — so switching accounts in one tab moves the console to the new person's
 * language and theme immediately rather than leaving them in the previous operator's.
 *
 * Per account PER BROWSER. Not a server-side profile; it does not follow anyone to a second
 * machine. That needs a preferences table and an endpoint, which is a different change.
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
