# Version 112 — French by default, portal fully translated, per-account preferences, console shell + identity

> **Base branch:** `version_111`
> **New containers:** None · **SDK:** 1.6.5 (no bump) · **Migration:** none (head stays `0021_ticket_updated_at`)
> **Rebuild:** both web bundles · **Backend:** seed data only

---

## 1. Seeded requests are French

`seed_portal_activity.py` was written multilingual — Arabic for the Arabic-speaking pilot customer,
English for the English-speaking one. On a fresh database that made the product look like three
products stitched together. Everything the seed writes is now French: ticket subjects, call
transcripts, callback windows and outcome notes.

Applied to the running database by deleting only the rows the seed owns (`PS-*` references,
`ps-*` LiveKit rooms) and re-running. **The agent's own tickets — `GLPI-14` … `GLPI-24` — were not
touched.** Re-run is still a no-op: `nothing new (already seeded)`.

A caller whose account says Arabic still gets an Arabic conversation at runtime. That is the
agent's job, not the seed's.

## 2. French is the default, everywhere

| Surface | Before | After |
| --- | --- | --- |
| Customer portal | `en` | **`fr`** |
| Admin console | `en` | **`fr`** |
| Agent worker | already `fr` | unchanged (`DEFAULT_LANGUAGE`, verified) |
| `crm.customers.preferred_language` | already `'fr'` | unchanged |

Both pre-paint boot scripts fall back to `fr` too, so a brand-new visitor gets French **before the
first frame** rather than a flash of English. Verified in the browser with an empty store:
`<html lang="fr">`, and the login page reads *"Connectez-vous à votre espace client."*

Nothing switches automatically. There is no `navigator.language` sniffing anywhere — the language
changes when a person changes it, and not before.

## 3. Preferences are per account, not per browser

Both stores were a single localStorage key, so two people sharing a machine — or one person testing
two pilot logins, which is the normal case here — inherited each other's language, theme and
density. Signing in as someone else and finding the interface in *their* language is not a
preference surviving; it is a preference leaking.

Each account now gets its own bucket (`portal_preferences::<customerId>`,
`admin_console_preferences::<email>`), with a pointer key holding whoever is signed in. The pointer
exists because the **pre-paint script runs before any bundle** and cannot ask the router who is
logged in — it can only read localStorage. Both shells write the pointer as soon as the session
resolves, and the existing shared key is inherited once so nobody loses settings they already had.

Scope, stated honestly: this is per account **per browser**. It is not a server-side profile and it
does not follow anyone to a second device — that needs a preferences table and an endpoint on both
front ends.

Five new tests lock it down, including that the boot script finds the right bucket through the
pointer.

## 4. The customer portal is fully translated

`copy.ts` held every visible string in the product (chapitre 55, *"aucune chaine visible n'est
ecrite dans un composant"*). That discipline is what made this a single change instead of a
rewrite: translating the one file translates every screen.

- **394 units**, complete in French — assistant states, help answers, billing prose, every status
  label, every empty state, every formatter.
- Fallback chain is **`ar → fr → en`, not `ar → en`**. French is the market's language, so an
  Arabic-speaking customer meeting an untranslated key is better served by the French.
- The hook result is named `copy`, so `const copy = useCopy();` left all **366 existing call sites
  unchanged**. Only 19 module-scope constants needed real work — they held labels evaluated at
  import time, before any locale is known, and now hold keys.

**Five strings were still hardcoded in components** — `Email`, `Password` (×2) and two `aria-label`s
— which is exactly what the rule forbids and exactly why the French login page still had English on
it. They are in the decks now. A sweep confirms **0 hardcoded visible strings remain in the portal.**

Three tests enforce it: every locale resolves the same key set (no locale may *invent* or *lose* a
key — this caught two invented keys), the French deck has **no key falling back to English**, and
Arabic falls back to French rather than English.

## 5. Admin console — identity and shell

**New brand mark.** The shield-and-tick said "security", which this console is not: it is a
supervision surface. (Superseded once more — see the addendum at the foot of this document for the
mark that shipped.)

**Topbar reorganised to match the portal.** It was a name/role block, an avatar, a hairline, and a
bare sign-out `IconButton` — six things in a row with the one destructive control among them
unlabelled and adjacent to the theme toggle. The hairline was a note that the layout was wrong, not
a fix for it. Now: assurance chip, language, theme, then everything about *you* behind one account
control. Sign-out is inside it, last, under a divider. Three items — Settings, Audit
(administrators only, gated on the same `minimumRole` the sidebar uses) and Sign out.

*"Sign out of every device"* is deliberately not there despite the endpoint existing: it kills the
current session too and belongs behind the confirmation it already has on /settings.

**Page heads and status vocabulary translated.** These were the visible half of the complaint:

- `PAGE_META` — the title and subtitle at the top of **every** screen — was an English literal read
  straight out of `nav.ts` while the sidebar three inches away went through `t()`. 34 strings, now
  keyed; the title reuses the sidebar's own `nav.*` key so a destination cannot be called one thing
  in the rail and another on its own page.
- `STATUS` (chapter 1.7) — 30 labels driving every status chip in the product, the most repeated
  text in the console. Shape and level stayed; only the word moved behind a key.

Fifteen new tests assert every destination, page head and status resolves non-empty in all three
locales, and that French leaves no English behind on those surfaces.

## 6. Settings verified against the running stack

| Setting | Result |
| --- | --- |
| Agent language (portal → CRM) | **Works.** `PUT /me/profile/language` → `preferred_language` `en → ar → en`, read back each time. This is the column the agent-worker reads at session start. |
| Password change — client | **Works.** `POST /api/v1/auth/password` → `401 Incorrect password` on a wrong current password. |
| Password change — admin | **Works.** Same endpoint, same correct rejection. |
| Client/staff scope isolation | **Correct.** An admin token on `/me/sessions` → `403`. |

Both probes were non-destructive: `change_password` does not touch `failed_attempts`, so no lockout
risk, and no password was altered. Sessions were minted server-side through
`portal_auth.open_session` (which takes an account object — no password was entered or guessed) and
revoked afterwards.

---

## What is NOT done, precisely

**The admin console's page body copy is still English: 587 strings across 63 files** (down from 651
in 64). The shell, all 17 page heads, all 30 status labels and the account menu are translated; the
per-page prose is not.

This is not a shortcut I took quietly — it is a genuinely large, separate piece of work, and the
reason is structural rather than lazy. The portal had every string in one file by design, so one
file translated the product. The console never had that rule, so its strings are spread across 63
files and each one has to be extracted to a key before it can be translated at all. The biggest
concentrations are `overview.tsx` (45), `settings.tsx` (29), `callbacks.tsx` (21) and
`reference.tsx` (21).

Doing that badly in a hurry would produce a console that is broken in three languages instead of
working in one. Say the word and it is the next piece — the machinery, the dictionary and the tests
are all in place now, so it is extraction and translation rather than design.

---

## Validation

**Customer portal** — tsc clean · eslint 0 errors (2 pre-existing warnings) · **101 tests passing**
(was 93) · build exit 0 · 0 hardcoded visible strings.

**Admin console** — tsc clean · eslint 0 errors (8 pre-existing warnings) · **165 tests passing**
(was 150) · build exit 0.

The suite setup now pins the console's test locale to English: a test asserting
`getByRole("button", { name: "Next page" })` is testing pagination and must not start failing
because somebody improved a French translation. Language is tested deliberately in `i18n.test.ts`,
not incidentally by every other file.

**Browser** — empty store → `lang="fr"` before first paint, login page fully French. Deck verified
live: formatters translate (`Page 2 of 5 · 43 items` → `Page 2 sur 5 · 43 éléments`), Arabic falls
back to French where untranslated and overrides where it can.

**Database** — 11 seeded tickets across the three pilot customers, all French, seed re-run is a
no-op.

---

## Addendum — the console's shell is now cut from the portal's pattern

Three follow-ups: a third brand mark, and the two shell surfaces re-measured against the portal.

### The mark, attempt three

The hub-and-satellites was clever and illegible. Four tiles in a two-by-two grid, the first one
filled: that is what the console *is* — a set of surfaces you move between, with one open. It reads
at 16px, which is the only size that matters.

**And the plate is no longer inverted.** It was `bg-n-12 text-n-0` — a *white* tile with a black
glyph — while the portal's is a dark plate with a white glyph. Two products side by side with
opposite marks do not read as one platform. The plate is now copied from the portal's rail header
token for token: 32px, `rounded-r-2`, `border-stroke-strong`, `surface-4` under `ink-1`,
`shadow-elev-1`. Verified in the browser: `rgb(33,33,33)` ground, `rgb(255,255,255)` glyph.

### Both shells re-cut to the portal's geometry

Content unchanged — same brand block, same sections, same items, badges and shortcut hints, same
account footer, same toggles. Every edit is a size, spacing token, radius, ink level or duration.

| | portal (reference) | console before | console now |
| --- | --- | --- | --- |
| rail width | `w-64` (256px) | `w-[236px]` | **`w-64`** |
| rail border | `stroke-subtle` | `stroke-default` | **`stroke-subtle`** |
| rail header | `h-16` `px-sp-6` | `h-[60px]` `px-sp-7` | **`h-16` `px-sp-6`** |
| brand block | name over version | name, version pushed to the far edge by `ml-auto` | **stacked** |
| nav region | `px-sp-4 py-sp-7` | `px-sp-5 py-sp-6` | **`px-sp-4 py-sp-7`** |
| section gap / label | `mb-sp-8` · `t-micro-2 px-sp-4 pb-sp-4` | `mb-sp-7` · `t-micro px-sp-3 mb-sp-3` | **matched** |
| nav item | `h-9 rounded-r-2 px-sp-4 gap-sp-5` `t-ui` | `min-h-9 rounded-r-3 px-sp-3 gap-sp-4` `text-sm` | **matched** |
| item motion | 200ms | 120ms | **200ms** |
| active icon / hover ink | `ink-2` / `ink-3` | `ink-1` / `ink-1` | **matched** |
| topbar | `h-16` `gap-sp-5`, border always | `h-[60px]` `gap-sp-6`, border on scroll | **matched** |
| page title | `t-title-2` | `t-title-3` | **`t-title-2`** |
| leading glyph | destination icon on a plate | *nothing* | **added** |
| shell inset | `lg:ps-64` | `lg:ps-[236px]` | **`lg:ps-64`** |

Two structural fixes fell out of it:

- **The active-nav stroke was drawing in the wrong place.** `.nav-item[data-active]::before` in
  styles.css hung it at `inset-inline-start: -12px` — *outside* the row, in the rail's padding — so
  it marked the rail's edge rather than the item, and a pseudo-element cannot animate from a state
  it does not have. It is an inline element now that grows its height from 0, like the portal's.
  The orphaned CSS rule is gone.
- **The trailing cluster stopped moving under the cursor.** The shortcut hint and the count badge
  shared one slot and swapped; now the hint sits before the badge and only fades, so the row holds
  its width at rest.

The top bar's leading glyph is read from the **same `NAV` table the sidebar draws from**, so the
mark beside a page's title is provably the one highlighted in the rail.

### Verified by measurement, not by eye

The same probe run in both apps, comparing resolved computed values rather than class names —
because matching class names prove nothing if the two apps' token scales differ:

| probe | portal | console |
| --- | --- | --- |
| rail header (`h-16 gap-sp-5 px-sp-6`) | 64px · gap 12 · pad 0 16 | **identical** |
| nav region (`px-sp-4 py-sp-7`) | pad 20 8 | **identical** |
| section label (`t-micro-2 px-sp-4 pb-sp-4`) | pad 0 8 8 8 | **identical** |
| nav item (`h-9 gap-sp-5 rounded-r-2 px-sp-4`) | 36px · gap 12 · radius 6 | **identical** |
| topbar (`h-16 gap-sp-5 px-sp-8`) | 64px · gap 12 · pad 0 24 | **identical** |
| surfaces | `#101010 / #1a1a1a / #212121`, ink `#fff / #4d4d4d` | **identical** |
| type scale | `t-title-2` 18/24/600 · `t-ui` 13/20/500 · `t-micro-2` 10/12/600 | **identical** |

Gate re-run: console tsc clean, eslint 0 errors, **165 tests**, build exit 0. Portal untouched and
still green — tsc clean, **101 tests**, build exit 0.

**Not verified:** the signed-in console shell as a rendered page. The admin login needs a password I
do not have and will not guess, so the sidebar and top bar were confirmed by measuring their exact
class strings in a live browser rather than by looking at the assembled screen. Worth one glance
from you after signing in.
