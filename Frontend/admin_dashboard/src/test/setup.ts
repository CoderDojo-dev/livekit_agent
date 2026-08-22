import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";
import { PREFERENCES_KEY, syncPreferences } from "@/lib/nexus/preferences";

/*
 * PIN THE INTERFACE LANGUAGE TO ENGLISH FOR THE SUITE.
 *
 * The console's default locale is now French, which is correct for the product and wrong for these
 * tests: a suite that asserts on `getByRole("button", { name: "Next page" })` is testing
 * PAGINATION, and it should not start failing because somebody improved a French translation.
 * Pinning here keeps every existing assertion meaningful and keeps the language a thing tested
 * deliberately (see i18n.test.ts) rather than incidentally by every other file.
 *
 * `syncPreferences()` is required as well as the write: the store caches its first read, so
 * setting localStorage alone would not reach a module that had already been imported.
 */
beforeEach(() => {
  window.localStorage.setItem(PREFERENCES_KEY, JSON.stringify({ locale: "en" }));
  syncPreferences();
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});
