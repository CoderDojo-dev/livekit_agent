import { describe, expect, it } from "vitest";
import { LOCALES, isRtl, translate, type TranslationKey } from "./i18n";
import { NAV, PAGE_META } from "./nav";
import { STATUS } from "./status";
import { DEFAULT_PREFERENCES } from "./preferences";

/*
 * The console's translation contract.
 *
 * The type system already guarantees a dictionary cannot hold a key English does not have. What it
 * cannot catch is an EMPTY or MISSING translation: both type-check, and both render as a blank
 * chip or as an English word on a French page — which is the failure this suite exists for.
 */

const SHELL_KEYS: TranslationKey[] = [
  "shell.account",
  "shell.signOut",
  "shell.language",
  "shell.secure",
  "shell.primaryNavigation",
  "common.search",
  "common.save",
  "common.cancel",
  "common.retry",
  "pager.previous",
  "pager.next",
  "state.empty",
  "state.error",
];

describe("console locales", () => {
  it("defaults to French", () => {
    // French is the product's default across the portal, the console and the agent.
    expect(DEFAULT_PREFERENCES.locale).toBe("fr");
  });

  it("mirrors the layout for Arabic and only for Arabic", () => {
    expect(isRtl("ar")).toBe(true);
    expect(isRtl("fr")).toBe(false);
    expect(isRtl("en")).toBe(false);
  });
});

describe("every navigable surface is named in every locale", () => {
  for (const locale of LOCALES) {
    it(`names all ${NAV.length} destinations in ${locale}`, () => {
      for (const item of NAV) {
        expect(translate(locale, `nav.${item.id}` as TranslationKey).trim()).not.toBe("");
      }
    });

    it(`titles and describes every page in ${locale}`, () => {
      // PAGE_META is the top bar of every screen. It used to be an English literal read straight
      // out of nav.ts while the sidebar beside it went through t(), which is what made the console
      // look half-translated however good the dictionary was.
      for (const [href, meta] of Object.entries(PAGE_META)) {
        expect(translate(locale, meta.titleKey).trim(), `${href} title`).not.toBe("");
        expect(translate(locale, meta.subtitleKey).trim(), `${href} subtitle`).not.toBe("");
      }
    });

    it(`labels all ${Object.keys(STATUS).length} statuses in ${locale}`, () => {
      // The status chip is the most repeated text in the console.
      for (const [name, def] of Object.entries(STATUS)) {
        expect(translate(locale, def.labelKey).trim(), name).not.toBe("");
      }
    });

    it(`carries the repeated shell vocabulary in ${locale}`, () => {
      for (const key of SHELL_KEYS) {
        expect(translate(locale, key).trim(), key).not.toBe("");
      }
    });
  }
});

describe("French leaves no English behind on the translated surfaces", () => {
  // These are the surfaces converted so far. Page BODY prose is still English by design and is
  // deliberately NOT asserted here — see the note in i18n.ts.
  // Words French and English genuinely share. Each is listed because the French IS the English,
  // not because nobody has looked at it.
  const SHARED = new Set<string>([
    "nav.tickets",
    "nav.settings",
    "nav.audit",
    "nav.notifications",
    "nav.agents",
  ]);

  it("translates every nav label, page head and status", () => {
    const untranslated: string[] = [];
    const check = (key: TranslationKey) => {
      if (SHARED.has(key)) return;
      if (translate("fr", key) === translate("en", key)) untranslated.push(key);
    };
    for (const item of NAV) check(`nav.${item.id}` as TranslationKey);
    for (const meta of Object.values(PAGE_META)) {
      check(meta.titleKey);
      check(meta.subtitleKey);
    }
    for (const def of Object.values(STATUS)) check(def.labelKey);
    expect(untranslated).toEqual([]);
  });
});
