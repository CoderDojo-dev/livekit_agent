import { describe, expect, it } from "vitest";
import { copyEn as copy, copyFor } from "./copy";
import { LOCALES } from "./i18n";
import { DEFAULT_PREFERENCES } from "./preferences";
import { NAV } from "./nav";

describe("copy deck integrity", () => {
  it("covers all nine orb states", () => {
    for (const state of [
      "disconnected",
      "connecting",
      "preConnect",
      "initializing",
      "idle",
      "listening",
      "thinking",
      "speaking",
      "failed",
    ]) {
      expect(copy.assistant.state[state as keyof typeof copy.assistant.state]).toBeTruthy();
    }
  });

  it("covers all five ticket statuses (pending was missing)", () => {
    for (const status of ["open", "in_progress", "pending", "resolved", "closed"]) {
      expect(
        copy.labels.requestStatus[status as keyof typeof copy.labels.requestStatus],
      ).toBeTruthy();
    }
  });

  it("declares one nav destination per route", () => {
    const count = NAV.reduce((total, group) => total + group.items.length, 0);
    expect(count).toBe(10); // the comments used to say eleven
  });
});

/*
 * Locale coverage.
 *
 * The merge falls back per key, which is what makes an incomplete translation safe — and also what
 * makes it INVISIBLE. A French customer meeting an English string is the exact failure the deck
 * exists to prevent, and French is the product's default language, so the French deck is asserted
 * COMPLETE rather than merely valid. Arabic is allowed to be partial for now and falls back to
 * French, which is the right second language for this market.
 */
function leaves(node: unknown, path: string[] = [], out: [string, string][] = []) {
  if (typeof node === "string") {
    out.push([path.join("."), node]);
  } else if (Array.isArray(node)) {
    node.forEach((item, index) => leaves(item, [...path, String(index)], out));
  } else if (node && typeof node === "object") {
    for (const [key, value] of Object.entries(node)) leaves(value, [...path, key], out);
  }
  return out;
}

describe("locale decks", () => {
  const english = new Map(leaves(copyFor("en")));
  const french = new Map(leaves(copyFor("fr")));

  it("resolves the same key set in every locale — no locale may invent or lose a key", () => {
    for (const locale of ["fr", "ar"] as const) {
      const keys = new Set(leaves(copyFor(locale)).map(([key]) => key));
      const missing = [...english.keys()].filter((key) => !keys.has(key));
      const invented = [...keys].filter((key) => !english.has(key));
      // `invented` is the one this caught in practice: a translation can add a key the English
      // deck does not have, because the deck is assigned through a reference and TypeScript's
      // excess-property check does not apply to a non-fresh object.
      expect({ locale, missing, invented }).toEqual({ locale, missing: [], invented: [] });
    }
  });

  it("translates every French string — no key falls back to English", () => {
    // Proper nouns and codes are legitimately identical across languages; everything else must
    // differ from the English, because an identical string means the key was never translated.
    const SHARED = new Set([
      "brand.name",
      "brand.titleSuffix",
      "shell.notifications",
      "activity.tabs.conversations",
      "labels.channel.whatsapp",
      "labels.notificationChannel.whatsapp",
      "labels.channel.web",
      "labels.rechargeChannel.web",
      "labels.rechargeChannel.ussd",
      "preferences.agentLanguageOptions.fr",
      "preferences.agentLanguageOptions.ar",
      "preferences.agentLanguageOptions.en",
      "assistant.stream.assistant",
      "personas.fallback",
      "personas.TriageAgent",
      "activity.cadence.agent",
      "common.notApplicable",
      "labels.balanceType.sms",
      "about.how.0.n",
      "about.how.1.n",
      "about.how.2.n",
      "about.how.3.n",
      // Words French and English genuinely share. Each is here because the French IS the English,
      // not because nobody has looked at it.
      "activity.tabs.secondary.messages",
      "billing.total",
      "profile.nav.contact",
      "profile.contact",
      "common.pagination",
      "labels.channel.chat",
      "labels.speaker.agent",
      // A version stamp and a proper noun.
      "brand.version",
      "login.title",
    ]);

    const untranslated = [...english]
      .filter(([key, value]) => {
        // `.id` is never visible text — it is the key the prompt icon map is looked up by, so it
        // MUST be identical across locales. A translated id would silently lose the glyph.
        if (key.endsWith(".id")) return false;
        return !SHARED.has(key) && french.get(key) === value;
      })
      .map(([key]) => key);

    expect(untranslated).toEqual([]);
  });

  it("falls back Arabic -> French, never Arabic -> English", () => {
    const arabic = new Map(leaves(copyFor("ar")));
    // "billing.amountDue" has no Arabic entry yet, so it must surface the FRENCH.
    expect(arabic.get("billing.amountDue")).toBe(french.get("billing.amountDue"));
    expect(arabic.get("billing.amountDue")).not.toBe(english.get("billing.amountDue"));
    // And a key Arabic DOES define wins over both.
    expect(arabic.get("shell.signOut")).not.toBe(french.get("shell.signOut"));
  });
});

/*
 * The three appearance controls are keyed by the value that gets STORED, never by the word shown.
 *
 * This is a regression guard with a specific bug behind it. `themes`, `densities` and `textSizes`
 * were arrays of English words, and preferences.tsx picked the selection by comparing the label to
 * a literal — `value === "Light"`. Translating the deck broke all three at once: on the French
 * deck the comparison matched nothing, so every click on Theme, Density and Text size resolved to
 * the fallback branch and the controls did nothing at all. French is the default locale, so that
 * was every customer.
 *
 * Keys are identity and may not be translated; only the labels may. Both halves are asserted,
 * because a translation that "helpfully" renames a key would put the bug straight back.
 */
describe("appearance options are keyed by value", () => {
  const MAPS = ["themes", "densities", "textSizes"] as const;

  it("uses exactly the values the preference store can hold", () => {
    expect(Object.keys(copy.preferences.themes).sort()).toEqual(["dark", "light"]);
    expect(Object.keys(copy.preferences.densities).sort()).toEqual(["comfortable", "compact"]);
    expect(Object.keys(copy.preferences.textSizes).sort()).toEqual(["default", "large"]);

    // Tied to the store rather than only to a literal list: whatever the defaults are, the
    // control must be able to render them as the selected option.
    expect(copy.preferences.themes[DEFAULT_PREFERENCES.theme]).toBeTruthy();
    expect(copy.preferences.densities[DEFAULT_PREFERENCES.density]).toBeTruthy();
    expect(copy.preferences.textSizes[DEFAULT_PREFERENCES.textSize]).toBeTruthy();
  });

  it("keeps the keys identical in every locale and translates only the labels", () => {
    for (const locale of LOCALES) {
      const deck = copyFor(locale);
      for (const map of MAPS) {
        expect({ locale, map, keys: Object.keys(deck.preferences[map]).sort() }).toEqual({
          locale,
          map,
          keys: Object.keys(copy.preferences[map]).sort(),
        });
      }
    }

    // And the labels really are translated, so the test above is asserting something.
    expect(copyFor("fr").preferences.themes.light).not.toBe(copy.preferences.themes.light);
  });
});
