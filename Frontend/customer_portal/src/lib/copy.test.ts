import { describe, expect, it } from "vitest";
import { copyEn as copy, copyFor } from "./copy";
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
