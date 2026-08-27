import { useState } from "react";
import { createFileRoute } from "@tanstack/react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { brand, useCopy, pageTitle } from "@/lib/copy";
import { Brain, Languages, Palette, Volume2 } from "lucide-react";
import { LOCALES, LOCALE_LABEL, LOCALE_SHORT, useTranslation } from "@/lib/i18n";
import {
  Button,
  Card,
  Divider,
  Segmented,
  SectionLabel,
  SwitchRow,
} from "@/components/portal/primitives";
import { PageSection, SkeletonLine } from "@/components/portal/data";
import { SettingsNav } from "@/components/portal/settings-nav";
import { updatePreferences, usePreferences } from "@/lib/preferences";
import { usePortalSession } from "@/lib/use-portal-session";
import { qk } from "@/lib/query-keys";
import { errorMessage } from "@/lib/api/errors";
import {
  AGENT_LANGUAGES,
  DEFAULT_AGENT_LANGUAGE,
  fetchProfileDetail,
  isAgentLanguage,
  setPreferredLanguage,
  type AgentLanguage,
} from "@/lib/api/me.server";
import { fetchMemory, resetMemory, setMemoryEnabled } from "@/lib/api/memory.server";
import { relative } from "@/lib/format";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/_portal/preferences")({
  head: () => ({
    meta: [
      { title: pageTitle("Preferences") },
      {
        name: "description",
        content:
          "Presentation settings for the portal: theme, density, text size, captions, and reduced motion.",
      },
      { property: "og:title", content: brand.name },
      {
        property: "og:description",
        content: "How the portal looks, and how the assistant shows captions.",
      },
    ],
  }),
  component: PreferencesScreen,
});

/* Holds the deck KEY, not the label: this array is built at import time, and the
   customer's language is not known until render. */
const SECTIONS = [
  { id: "appearance", icon: Palette },
  { id: "voice", icon: Volume2 },
  { id: "language", icon: Languages },
  { id: "memory", icon: Brain },
] as const;

/**
 * INTERFACE language — what the SCREEN is written in.
 *
 * Deliberately rendered directly above the agent-language control below it, because the two are
 * the portal's single most confusable pair of settings and separating them across two screens is
 * how a customer ends up with an Arabic interface, a French assistant, and no idea which control
 * did which. Side by side, each with its own sentence saying what it does NOT change, the
 * distinction takes one read.
 *
 * This one is presentation-only: localStorage, applied to <html lang/dir>, never sent anywhere.
 */
function InterfaceLanguageRow() {
  const { locale, t } = useTranslation();

  return (
    <div>
      <div className="t-label text-ink-4">{t("preferences.interfaceLanguage")}</div>
      <p className="t-caption mt-sp-2 max-w-xl text-ink-4">
        {t("preferences.interfaceLanguageHint")}
      </p>
      <div
        role="group"
        aria-label={t("preferences.interfaceLanguage")}
        className="mt-sp-5 inline-flex overflow-hidden rounded-r-2 border border-stroke-default"
      >
        {LOCALES.map((option, index) => {
          const selected = option === locale;
          return (
            <button
              key={option}
              type="button"
              /* Each option declares its own language and direction so the browser shapes the
                 Arabic label correctly even while the page around it is still in English. */
              lang={option}
              dir={option === "ar" ? "rtl" : "ltr"}
              onClick={() => updatePreferences({ locale: option })}
              aria-pressed={selected}
              className={cn(
                "focus-ring t-label flex h-8 items-center gap-sp-3 px-sp-6 transition-colors duration-200",
                index > 0 && "border-s border-stroke-default",
                selected
                  ? "bg-n-12 text-ink-inverse"
                  : "bg-surface-2 text-ink-3 hover:bg-surface-3 hover:text-ink-1",
              )}
            >
              <span className="t-mono-s opacity-70">{LOCALE_SHORT[option]}</span>
              {LOCALE_LABEL[option]}
            </button>
          );
        })}
      </div>
    </div>
  );
}

/*
 * The saved preference is a CRM field (crm.customers.preferred_language), not a
 * browser setting, so it deliberately does NOT go through lib/preferences: that
 * store is presentation-only and never reaches a server. Adding it there would
 * be a second, silently-diverging copy of a value the agent worker reads from
 * the database at session start.
 */
function LanguageSection() {
  const copy = useCopy();
  const session = usePortalSession();
  const queryClient = useQueryClient();
  const cid = session?.customerId ?? "unknown";
  const [pending, setPending] = useState<AgentLanguage | null>(null);

  const profile = useQuery({
    queryKey: qk.profileDetail(cid),
    queryFn: () => fetchProfileDetail(),
    staleTime: 30_000,
  });

  // The column is NOT NULL with a 'fr' default, but a value the portal does not
  // recognise must read as "no preference" rather than select nothing at all.
  const stored = profile.data?.preferred_language;
  const current: AgentLanguage = isAgentLanguage(stored) ? stored : DEFAULT_AGENT_LANGUAGE;

  async function choose(language: AgentLanguage) {
    if (pending !== null) return;
    const label = copy.preferences.agentLanguageOptions[language];
    if (language === current) {
      toast.message(copy.preferences.agentLanguageUnchanged);
      return;
    }
    setPending(language);
    try {
      await setPreferredLanguage({ data: { language } });
      await queryClient.invalidateQueries({ queryKey: qk.profileDetail(cid) });
      toast.success(copy.preferences.agentLanguageSaved(label));
    } catch (caught) {
      toast.error(errorMessage(caught));
    } finally {
      setPending(null);
    }
  }

  return (
    <Card>
      <SectionLabel>{copy.preferences.language}</SectionLabel>
      <div className="mt-sp-7">
        <InterfaceLanguageRow />
      </div>
      <Divider className="my-sp-7" />
      <div>
        <div className="t-label text-ink-4">{copy.preferences.agentLanguage}</div>
        <p className="t-caption mt-sp-2 text-ink-4">{copy.preferences.agentLanguageHint}</p>
        <div className="mt-sp-5">
          {profile.isPending ? (
            <SkeletonLine className="h-8 w-56 rounded-r-2" />
          ) : (
            <div
              role="group"
              aria-label={copy.preferences.agentLanguage}
              className="inline-flex overflow-hidden rounded-r-2 border border-stroke-default"
            >
              {AGENT_LANGUAGES.map((code, i) => {
                const selected = code === current;
                const busy = pending === code;
                return (
                  <button
                    key={code}
                    type="button"
                    lang={code}
                    onClick={() => void choose(code)}
                    aria-pressed={selected}
                    aria-busy={busy}
                    disabled={pending !== null}
                    className={cn(
                      "focus-ring t-label h-8 px-sp-6 transition-colors duration-200 disabled:cursor-not-allowed",
                      i > 0 && "border-s border-stroke-default",
                      selected
                        ? "bg-n-12 text-ink-inverse"
                        : "bg-surface-2 text-ink-3 hover:bg-surface-3 hover:text-ink-1",
                      pending !== null && !busy && "opacity-60",
                    )}
                  >
                    {busy
                      ? copy.preferences.agentLanguageSaving
                      : copy.preferences.agentLanguageOptions[code]}
                  </button>
                );
              })}
            </div>
          )}
        </div>
        <Divider className="my-sp-7" />
        <p className="t-caption text-ink-4">{copy.preferences.agentLanguageNote}</p>
      </div>
    </Card>
  );
}

/**
 * ASSISTANT MEMORY — what the assistant carries between conversations, and the two controls
 * the customer has over it.
 *
 * The screen is built around one distinction, because getting it wrong makes the feature feel
 * broken in both directions:
 *
 *   - Conversation memory (how many past conversations, when the last one was) IS cleared by
 *     the reset. That is what the customer is asking for.
 *   - Open requests and claims are NOT, and are shown under an explicit "what this does not
 *     change" heading. They are the customer's file, not our recollection of it, and an
 *     assistant that "forgot" a live complaint would be broken rather than discreet.
 *
 * The reset is a two-step: a destructive-sounding action that fires on first click is the kind
 * a customer presses by accident and then does not trust afterwards.
 */
function MemorySection() {
  const copy = useCopy();
  const session = usePortalSession();
  const queryClient = useQueryClient();
  const cid = session?.customerId ?? "unknown";
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState<"toggle" | "reset" | null>(null);

  /* No `enabled` gate on the session, matching the profile query above. /_portal's beforeLoad
     redirects to /login when the cookie is missing, so a screen only ever renders signed in; the
     session is a CACHE KEY here, and gating on it left the query permanently disabled on the
     render paths where the loader data types resolve as undefined. */
  const memory = useQuery({
    queryKey: qk.memory(cid),
    queryFn: () => fetchMemory(),
    staleTime: 30_000,
  });

  const state = memory.data;

  async function toggle(enabled: boolean) {
    setBusy("toggle");
    try {
      await setMemoryEnabled({ data: { enabled } });
      await queryClient.invalidateQueries({ queryKey: qk.memory(cid) });
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  async function reset() {
    setBusy("reset");
    try {
      await resetMemory();
      await queryClient.invalidateQueries({ queryKey: qk.memory(cid) });
      setConfirming(false);
      toast.success(copy.preferences.memoryResetDone);
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  return (
    <Card>
      <SectionLabel>{copy.preferences.memory}</SectionLabel>

      <div className="mt-sp-7 space-y-sp-7">
        {memory.isPending ? (
          <SkeletonLine className="h-8 w-72 rounded-r-2" />
        ) : (
          <>
            <SwitchRow
              label={copy.preferences.memoryToggle.label}
              description={copy.preferences.memoryToggle.description}
              checked={Boolean(state?.enabled)}
              onChange={(value) => void toggle(value)}
            />

            <Divider />

            <div className="t-caption space-y-sp-2 text-ink-4">
              {state?.enabled ? (
                <>
                  <p>
                    {state.conversations_remembered > 0
                      ? copy.preferences.memoryRemembers(state.conversations_remembered)
                      : copy.preferences.memoryNothing}
                  </p>
                  {state.last_conversation_at ? (
                    <p>{copy.preferences.memoryLast(relative(state.last_conversation_at))}</p>
                  ) : null}
                </>
              ) : (
                <p>{copy.preferences.memoryOff}</p>
              )}
            </div>

            <Divider />

            <div>
              <div className="t-label text-ink-4">{copy.preferences.memoryResetTitle}</div>
              <p className="t-caption mt-sp-2 max-w-xl text-ink-4">
                {copy.preferences.memoryResetDescription}
              </p>
              <div className="mt-sp-5">
                {confirming ? (
                  <div className="flex flex-wrap items-center gap-sp-4">
                    <Button
                      type="button"
                      variant="danger"
                      size="sm"
                      disabled={busy !== null}
                      aria-busy={busy === "reset"}
                      onClick={() => void reset()}
                    >
                      {busy === "reset"
                        ? copy.preferences.memoryResetBusy
                        : copy.preferences.memoryResetAction}
                    </Button>
                    <Button
                      type="button"
                      variant="quiet"
                      size="sm"
                      disabled={busy !== null}
                      onClick={() => setConfirming(false)}
                    >
                      {copy.common.close}
                    </Button>
                  </div>
                ) : (
                  <Button
                    type="button"
                    variant="danger"
                    size="sm"
                    disabled={busy !== null || !state}
                    onClick={() => setConfirming(true)}
                  >
                    {copy.preferences.memoryResetAction}
                  </Button>
                )}
              </div>
            </div>

            {/* The honesty block. A reset that silently left these behind would read as a bug;
                saying so up front is what makes the control trustworthy. */}
            <Divider />
            <div>
              <div className="t-label text-ink-4">{copy.preferences.memoryKeepsTitle}</div>
              <ul className="t-caption mt-sp-3 space-y-sp-2 text-ink-4">
                {state && state.open_requests > 0 ? (
                  <li>{copy.preferences.memoryKeepsRequests(state.open_requests)}</li>
                ) : null}
                {state && state.open_claims > 0 ? (
                  <li>{copy.preferences.memoryKeepsClaims(state.open_claims)}</li>
                ) : null}
                <li>{copy.preferences.memoryKeepsNote}</li>
              </ul>
            </div>
          </>
        )}
      </div>
    </Card>
  );
}

function PreferencesScreen() {
  const copy = useCopy();
  const [section, setSection] = useState<(typeof SECTIONS)[number]["id"]>("appearance");
  // Read through the store, not useState: the server render has no
  // localStorage, so a lazy initialiser hydrates the controls out of sync with
  // the document the head script already styled.
  const prefs = usePreferences();
  const update = updatePreferences;
  /* The section list holds keys; the labels are resolved here, where the locale is known. */
  const sections = SECTIONS.map((s) => ({ ...s, label: copy.preferences.nav[s.id] }));

  return (
    <div className="grid gap-sp-8 lg:grid-cols-[220px_minmax(0,1fr)]">
      <SettingsNav
        sections={sections}
        value={section}
        onChange={setSection}
        label={copy.preferences.navLabel}
      />

      <div className="space-y-sp-8">
        {section === "appearance" && (
          <PageSection>
            <Card>
              <SectionLabel>{copy.preferences.appearance}</SectionLabel>
              <div className="mt-sp-7 space-y-sp-7">
                <div>
                  <div className="t-label text-ink-4">{copy.preferences.theme}</div>
                  <div className="mt-sp-4">
                    <Segmented
                      label={copy.preferences.theme}
                      options={[
                        { value: "dark", label: copy.preferences.themes.dark },
                        { value: "light", label: copy.preferences.themes.light },
                      ]}
                      value={prefs.theme}
                      onChange={(theme) => update({ theme })}
                    />
                  </div>
                </div>
                <div>
                  <div className="t-label text-ink-4">{copy.preferences.density}</div>
                  <div className="mt-sp-4">
                    <Segmented
                      label={copy.preferences.density}
                      options={[
                        { value: "comfortable", label: copy.preferences.densities.comfortable },
                        { value: "compact", label: copy.preferences.densities.compact },
                      ]}
                      value={prefs.density}
                      onChange={(density) => update({ density })}
                    />
                  </div>
                </div>
                <div>
                  <div className="t-label text-ink-4">{copy.preferences.textSize}</div>
                  <div className="mt-sp-4">
                    <Segmented
                      label={copy.preferences.textSize}
                      options={[
                        { value: "default", label: copy.preferences.textSizes.default },
                        { value: "large", label: copy.preferences.textSizes.large },
                      ]}
                      value={prefs.textSize}
                      onChange={(textSize) => update({ textSize })}
                    />
                  </div>
                </div>
                <Divider />
                <SwitchRow
                  {...copy.preferences.switches.reduceMotion}
                  checked={prefs.reduceMotion}
                  onChange={(v) => update({ reduceMotion: v })}
                />
                <p className="t-caption text-ink-4">{copy.preferences.reduceMotionNote}</p>
                <Divider />
                {/* Sits under Appearance rather than under Voice: it is a backdrop, and the
                    customer looking for it is the one who came here to change how the portal
                    looks. Directly below reduce-motion, because that is the control it is most
                    likely to be confused with — see the note on `backgroundAnimation` in
                    lib/preferences.ts for why they are two settings and not one. */}
                <SwitchRow
                  {...copy.preferences.switches.backgroundAnimation}
                  checked={prefs.backgroundAnimation}
                  onChange={(v) => update({ backgroundAnimation: v })}
                />
                <p className="t-caption text-ink-4">{copy.preferences.backgroundAnimationNote}</p>
              </div>
            </Card>
          </PageSection>
        )}

        {section === "language" && (
          <PageSection>
            <LanguageSection />
          </PageSection>
        )}

        {section === "memory" && (
          <PageSection>
            <MemorySection />
          </PageSection>
        )}

        {section === "voice" && (
          <PageSection>
            <Card>
              <SectionLabel>{copy.preferences.voice}</SectionLabel>
              <div className="mt-sp-4 divide-y divide-stroke-subtle">
                <SwitchRow
                  {...copy.preferences.switches.captions}
                  checked={prefs.captions}
                  onChange={(v) => update({ captions: v })}
                />
              </div>
            </Card>
          </PageSection>
        )}
      </div>
    </div>
  );
}
