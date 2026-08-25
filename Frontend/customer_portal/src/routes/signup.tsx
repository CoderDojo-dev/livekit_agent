/**
 * THE account page. One form, two ways in.
 *
 * There were briefly two of these: /signup (claim a sign-in for a line you
 * already have) and /register (become a customer). They asked for a CIN, a
 * phone, an email and a password each, so from the outside they were the same
 * form twice, and the login screen offered both links stacked together. The two
 * operations really are different -- one creates a customer, the other links a
 * password to a customer who exists -- but that is a difference of ONE choice,
 * not of two pages. The choice is now a segmented control at the top, and
 * /register redirects here.
 */
import { useEffect, useId, useRef, useState } from "react";
import { createFileRoute, Link, useRouter } from "@tanstack/react-router";
import { Button, SectionLabel } from "@/components/portal/primitives";
import { AuthShell } from "@/components/portal/auth-shell";
import { SlidePanel, SlideTabs } from "@/components/portal/slide-tabs";
import { listCities, register, signup, type City } from "@/lib/api/auth.server";
import { errorMessage } from "@/lib/api/errors";
import { useCopy, pageTitle } from "@/lib/copy";
import { usePreferences } from "@/lib/preferences";

export const Route = createFileRoute("/signup")({
  head: () => ({
    meta: [
      { title: pageTitle("Create your access") },
      {
        name: "description",
        content: "Open a new account, or claim a sign-in for the line you already have.",
      },
    ],
  }),
  component: AccountPage,
});

type Mode = "new" | "existing";

/** The governorate name in the reader's own language, never a bare code. */
function cityName(city: City, locale: string): string {
  if (locale === "ar") return city.name_ar || city.name_fr || city.name_en;
  if (locale === "en") return city.name_en || city.name_fr || city.name_ar;
  return city.name_fr || city.name_en || city.name_ar;
}

const FIELD_BASE =
  "focus-ring t-ui-regular h-10 w-full rounded-r-2 border bg-surface-2 px-sp-5 text-ink-1 " +
  "placeholder:text-ink-5 transition-colors duration-200";

/**
 * One field, one shape. Every input on this page goes through here so the label,
 * the hint, the invalid state and the id wiring cannot drift between them -- the
 * previous version repeated the same twelve-line <label> block eight times.
 */
function Field({
  label,
  hint,
  invalid = false,
  wide = false,
  children,
}: {
  label: string;
  hint?: string | undefined;
  invalid?: boolean;
  wide?: boolean;
  children: (props: { id: string; className: string; "aria-invalid": boolean }) => React.ReactNode;
}) {
  const id = useId();
  return (
    <div className={wide ? "flex flex-col gap-sp-3 sm:col-span-2" : "flex flex-col gap-sp-3"}>
      <label htmlFor={id} className="t-label text-ink-4">
        {label}
      </label>
      {children({
        id,
        className: `${FIELD_BASE} ${invalid ? "border-stroke-ink" : "border-stroke-default"}`,
        "aria-invalid": invalid,
      })}
      {hint ? <span className="t-caption text-ink-5">{hint}</span> : null}
    </div>
  );
}

function AccountPage() {
  const copy = useCopy();
  const router = useRouter();
  const { locale } = usePreferences();

  const [mode, setMode] = useState<Mode>("new");
  const isNew = mode === "new";

  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [cin, setCin] = useState("");
  const [phone, setPhone] = useState("");
  const [cityCode, setCityCode] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");

  const [cities, setCities] = useState<City[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [pending, setPending] = useState(false);

  // Only the new-customer path needs the governorate list, so it is not fetched
  // for somebody who only came here to claim a sign-in.
  useEffect(() => {
    if (!isNew || cities !== null) return;
    let cancelled = false;
    listCities()
      .then((loaded) => {
        if (!cancelled) setCities(loaded);
      })
      // An empty list, not null: null means "still loading", and a dropdown stuck
      // on loading forever is worse than one that admits it could not load.
      .catch(() => {
        if (!cancelled) setCities([]);
      });
    return () => {
      cancelled = true;
    };
  }, [isNew, cities]);

  const mismatch = confirm.length > 0 && password !== confirm;

  const tabs = [
    { value: "new" as const, label: copy.account.modeNew },
    { value: "existing" as const, label: copy.account.modeExisting },
  ] as const;

  // The side the incoming panel travels FROM, matching how the two options read
  // as a sequence: "Nouveau client" is the start of the journey and arrives from
  // the right moving left; "Déjà une ligne" is the step you already took and
  // arrives from the left moving right. A ref, not state: it is read during the
  // render that follows a click and must not schedule one of its own.
  const direction = useRef(1);

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (password !== confirm) {
      setError(copy.register.mismatch);
      return;
    }
    setPending(true);
    setError(null);
    try {
      if (isNew) {
        await register({
          data: {
            firstName,
            lastName,
            nationalId: cin,
            contactNumber: phone,
            cityCode,
            email,
            password,
            // The language they are reading the form in becomes the language the
            // assistant greets them in and their notifications arrive in.
            preferredLanguage: locale,
          },
        });
      } else {
        await signup({ data: { email, password, cin, msisdn: phone } });
      }
      await router.invalidate();
      await router.navigate({ to: "/profile" });
    } catch (caught) {
      setError(caught);
      setPending(false);
    }
  }

  return (
    <AuthShell width={560} scaleToFit>
      <div className="mb-sp-7 flex flex-col items-center gap-sp-4 text-center">
        <h1 className="t-title-3 text-ink-1">{copy.account.title}</h1>
        <SlideTabs
          tabs={tabs}
          value={mode}
          onChange={(next) => {
            if (next === mode) return;
            // new -> enters from the right (+1); existing -> from the left (-1).
            direction.current = next === "new" ? 1 : -1;
            setMode(next);
            setError(null);
          }}
          label={copy.account.title}
        />
        <p className="t-caption max-w-[42ch] text-ink-4">
          {isNew ? copy.account.subtitleNew : copy.account.subtitleExisting}
        </p>
      </div>

      <SlidePanel panelKey={mode} direction={direction.current}>
        <form onSubmit={onSubmit} className="flex flex-col gap-sp-7">
          {isNew ? (
            <section className="flex flex-col gap-sp-5">
              <SectionLabel>{copy.account.sectionYou}</SectionLabel>
              <div className="grid grid-cols-1 gap-sp-5 sm:grid-cols-2">
                <Field label={copy.register.firstNameLabel}>
                  {(props) => (
                    <input
                      {...props}
                      type="text"
                      value={firstName}
                      onChange={(event) => setFirstName(event.target.value)}
                      autoComplete="given-name"
                      required
                    />
                  )}
                </Field>
                <Field label={copy.register.lastNameLabel}>
                  {(props) => (
                    <input
                      {...props}
                      type="text"
                      value={lastName}
                      onChange={(event) => setLastName(event.target.value)}
                      autoComplete="family-name"
                      required
                    />
                  )}
                </Field>
              </div>
            </section>
          ) : null}

          <section className="flex flex-col gap-sp-5">
            <SectionLabel>{copy.account.sectionReach}</SectionLabel>
            <div className="grid grid-cols-1 gap-sp-5 sm:grid-cols-2">
              <Field label={isNew ? copy.register.cinLabel : copy.signup.cinLabel}>
                {(props) => (
                  <input
                    {...props}
                    type="text"
                    value={cin}
                    onChange={(event) => setCin(event.target.value.replace(/\D/g, ""))}
                    autoComplete="off"
                    inputMode="numeric"
                    maxLength={isNew ? 8 : 4}
                    required
                  />
                )}
              </Field>
              <Field label={isNew ? copy.register.phoneLabel : copy.account.lineLabel}>
                {(props) => (
                  <input
                    {...props}
                    type="tel"
                    value={phone}
                    onChange={(event) => setPhone(event.target.value)}
                    autoComplete="tel"
                    placeholder="+216 …"
                    required
                  />
                )}
              </Field>
              {isNew ? (
                <Field
                  label={copy.register.cityLabel}
                  wide
                  hint={
                    cities !== null && cities.length === 0
                      ? copy.register.citiesUnavailable
                      : undefined
                  }
                >
                  {(props) => (
                    <select
                      {...props}
                      value={cityCode}
                      onChange={(event) => setCityCode(event.target.value)}
                      disabled={cities === null}
                      required
                    >
                      <option value="" disabled>
                        {copy.register.cityPlaceholder}
                      </option>
                      {(cities ?? []).map((city) => (
                        <option key={city.code} value={city.code}>
                          {cityName(city, locale)}
                        </option>
                      ))}
                    </select>
                  )}
                </Field>
              ) : null}
            </div>
          </section>

          <section className="flex flex-col gap-sp-5">
            <SectionLabel>{copy.account.sectionAccess}</SectionLabel>
            <div className="grid grid-cols-1 gap-sp-5 sm:grid-cols-2">
              <Field label={copy.register.emailLabel} wide>
                {(props) => (
                  <input
                    {...props}
                    type="email"
                    value={email}
                    onChange={(event) => setEmail(event.target.value)}
                    autoComplete="username"
                    required
                  />
                )}
              </Field>
              <Field label={copy.register.passwordLabel}>
                {(props) => (
                  <input
                    {...props}
                    type="password"
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                    autoComplete="new-password"
                    minLength={10}
                    required
                  />
                )}
              </Field>
              <Field
                label={copy.register.confirmLabel}
                invalid={mismatch}
                hint={mismatch ? copy.register.mismatch : undefined}
              >
                {(props) => (
                  <input
                    {...props}
                    type="password"
                    value={confirm}
                    onChange={(event) => setConfirm(event.target.value)}
                    autoComplete="new-password"
                    minLength={10}
                    required
                  />
                )}
              </Field>
            </div>
          </section>

          {isNew ? (
            <p className="t-caption rounded-r-2 border border-stroke-subtle bg-surface-2 px-sp-5 py-sp-4 text-ink-3">
              {copy.register.welcome}
            </p>
          ) : null}

          {error ? (
            <p
              role="alert"
              className="t-caption rounded-r-2 border border-stroke-ink bg-surface-2 px-sp-5 py-sp-4 text-ink-1"
            >
              {errorMessage(error)}
            </p>
          ) : null}

          <Button type="submit" variant="primary" className="w-full" disabled={pending || mismatch}>
            {pending
              ? isNew
                ? copy.account.pendingNew
                : copy.account.pendingExisting
              : isNew
                ? copy.account.submitNew
                : copy.account.submitExisting}
          </Button>
        </form>
      </SlidePanel>

      <div className="mt-sp-7 border-t border-stroke-subtle pt-sp-6 text-center">
        <Link to="/login" className="t-caption text-ink-3 hover:text-ink-1">
          {copy.account.haveOne}
        </Link>
      </div>
    </AuthShell>
  );
}
