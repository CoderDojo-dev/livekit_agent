import { createServerFn } from "@tanstack/react-start";
import { serverConfig } from "./config";
import { ApiError } from "./errors";
import { businessApi } from "./business-api";
import { clearSessionCookie, readSession, writeSessionCookie } from "./session.server";
import type { ClientSession } from "./session";

type LoginResponse = {
  token: string;
  expires_at: string;
  email: string;
  role: string;
  kind: string;
  customer_id: string | null;
};

/**
 * The portal is a client-only surface. business-api will happily authenticate a
 * conseiller/superviseur/administrateur here, but "client" is absent from
 * _ROLE_RANK, so such a session can reach nothing except /auth/*: the shell
 * would render and then 403 on every read. Refuse at the door instead, and
 * never persist a token we are not going to use.
 */
function assertClient(
  payload: LoginResponse,
  path: string,
): asserts payload is LoginResponse & { kind: "client"; customer_id: string } {
  if (payload.kind !== "client" || !payload.customer_id) {
    throw new ApiError(
      403,
      "This portal is for customer accounts. Staff should use the advisor console.",
      path,
    );
  }
}

/**
 * Credentials are verified by business-api against a scrypt hash in auth.portal_accounts.
 * This process no longer holds, compares, or can leak a password.
 */
async function postCredential<T>(path: string, body: Record<string, unknown>): Promise<T> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), serverConfig.requestTimeoutMs());

  let response: Response;
  try {
    response = await fetch(`${serverConfig.businessApiUrl()}${path}`, {
      method: "POST",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
      },
      body: JSON.stringify(body),
      signal: controller.signal,
    });
  } catch (cause) {
    const timedOut = (cause as Error)?.name === "AbortError";
    throw new ApiError(
      timedOut ? 504 : 503,
      timedOut ? "business-api did not respond in time" : "business-api is unreachable",
      path,
    );
  } finally {
    clearTimeout(timeout);
  }

  const raw = await response.text();

  if (!response.ok) {
    let detail = raw;
    try {
      const parsed = JSON.parse(raw) as { detail?: unknown };
      if (typeof parsed.detail === "string") detail = parsed.detail;
    } catch {
      /* non-JSON error body — keep the raw text */
    }
    throw new ApiError(response.status, detail, path);
  }

  try {
    return JSON.parse(raw) as T;
  } catch {
    throw new ApiError(502, "business-api returned a malformed JSON body", path);
  }
}

export const getSession = createServerFn({ method: "GET" }).handler(
  async (): Promise<ClientSession | null> => readSession(),
);

export const login = createServerFn({ method: "POST" })
  .validator((data: { email: string; password: string }) => {
    if (typeof data?.email !== "string" || typeof data?.password !== "string") {
      throw new ApiError(400, "Email and password are required", "login");
    }
    return { email: data.email.trim().toLowerCase(), password: data.password };
  })
  .handler(async ({ data }): Promise<ClientSession> => {
    const result = await postCredential<LoginResponse>("/api/v1/auth/login", {
      email: data.email,
      password: data.password,
    });

    assertClient(result, "/api/v1/auth/login");

    const session: ClientSession = {
      sub: result.email,
      role: "client",
      exp: Math.floor(new Date(result.expires_at).getTime() / 1000),
      token: result.token,
      customerId: result.customer_id,
    };

    await writeSessionCookie(session);
    return session;
  });

type SignupResponse = {
  email: string;
  kind: string;
  role: string;
  token: string;
  expires_at: string;
  customer_id: string | null;
};

export const signup = createServerFn({ method: "POST" })
  .validator((data: { email: string; password: string; cin: string; msisdn: string }) => {
    if (
      typeof data?.email !== "string" ||
      typeof data?.password !== "string" ||
      typeof data?.cin !== "string" ||
      typeof data?.msisdn !== "string"
    ) {
      throw new ApiError(400, "Email, password, CIN and phone number are required", "signup");
    }
    const cin = data.cin.replace(/\D/g, "");
    if (cin.length < 4) {
      throw new ApiError(400, "Enter at least the last four digits of your CIN", "signup");
    }
    return {
      email: data.email.trim().toLowerCase(),
      password: data.password,
      cin_last4: cin.slice(-4),
      msisdn: data.msisdn.replace(/\s/g, ""),
    };
  })
  .handler(async ({ data }): Promise<ClientSession> => {
    // The KYC record already exists in crm.customers. business-api links the new portal account
    // to it by matching the MSISDN on crm.subscriptions and proofing the last four CIN digits.
    const result = await postCredential<SignupResponse>("/api/v1/auth/signup", {
      email: data.email,
      password: data.password,
      cin_last4: data.cin_last4,
      msisdn: data.msisdn,
    });

    assertClient(result, "/api/v1/auth/signup");

    const session: ClientSession = {
      sub: result.email,
      role: "client",
      exp: Math.floor(new Date(result.expires_at).getTime() / 1000),
      token: result.token,
      customerId: result.customer_id,
    };

    await writeSessionCookie(session);
    return session;
  });

/* -------------------------------------------------------------------------- */
/* Opening a brand-new account                                                 */
/*                                                                            */
/* signup() above CLAIMS a sign-in for a line that already exists. This is the */
/* other direction: somebody with no line at all. Everything a telecom account */
/* needs beyond the four things a person knows about themselves -- an MSISDN,  */
/* a plan, a starting balance -- is chosen by business-api, because a person   */
/* cannot sensibly pick an offer before they have an account.                  */
/* -------------------------------------------------------------------------- */

export type City = {
  code: string;
  name_fr: string;
  name_ar: string;
  name_en: string;
};

/**
 * The governorate dropdown. Unauthenticated on purpose — it is read BEFORE the
 * account exists, so it cannot go through businessApi(), which attaches a session.
 */
export const listCities = createServerFn({ method: "GET" }).handler(async (): Promise<City[]> => {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), serverConfig.requestTimeoutMs());
  try {
    const response = await fetch(`${serverConfig.businessApiUrl()}/api/v1/reference/cities`, {
      headers: { Accept: "application/json" },
      signal: controller.signal,
    });
    if (!response.ok) {
      throw new ApiError(response.status, "Could not load the governorate list", "cities");
    }
    const body = (await response.json()) as { cities?: City[] };
    return body.cities ?? [];
  } catch (cause) {
    if (cause instanceof ApiError) throw cause;
    throw new ApiError(503, "business-api is unreachable", "cities");
  } finally {
    clearTimeout(timeout);
  }
});

type RegistrationInput = {
  firstName: string;
  lastName: string;
  nationalId: string;
  contactNumber: string;
  cityCode: string;
  email: string;
  password: string;
  preferredLanguage?: string;
};

export const register = createServerFn({ method: "POST" })
  .validator((data: RegistrationInput) => {
    const text = (value: unknown) => (typeof value === "string" ? value.trim() : "");
    const first = text(data?.firstName);
    const last = text(data?.lastName);
    const cin = text(data?.nationalId).replace(/\D/g, "");
    const phone = text(data?.contactNumber).replace(/[^\d+]/g, "");
    const city = text(data?.cityCode);
    const email = text(data?.email).toLowerCase();
    const password = typeof data?.password === "string" ? data.password : "";

    /* Shape only. Whether a CIN or a governorate actually exists is business-api's
       answer to give — duplicating that judgement here would let the two drift. */
    if (!first || !last) throw new ApiError(400, "Give your first and last name", "register");
    if (cin.length !== 8) throw new ApiError(400, "A CIN has 8 digits", "register");
    if (!phone) throw new ApiError(400, "Give a phone number", "register");
    if (!city) throw new ApiError(400, "Choose your governorate", "register");
    if (!email.includes("@")) throw new ApiError(400, "Give a valid email address", "register");
    if (!password) throw new ApiError(400, "Choose a password", "register");

    return {
      first_name: first,
      last_name: last,
      national_id: cin,
      contact_number: phone,
      city_code: city,
      email,
      password,
      preferred_language: text(data?.preferredLanguage) || "fr",
    };
  })
  .handler(async ({ data }): Promise<ClientSession> => {
    const result = await postCredential<SignupResponse>("/api/v1/auth/register", data);

    assertClient(result, "/api/v1/auth/register");

    const session: ClientSession = {
      sub: result.email,
      role: "client",
      exp: Math.floor(new Date(result.expires_at).getTime() / 1000),
      token: result.token,
      customerId: result.customer_id,
    };

    // Signed in straight away: making somebody who just typed a password type it
    // again is a needless step, and the backend already issued the token.
    await writeSessionCookie(session);
    return session;
  });

export const logout = createServerFn({ method: "POST" }).handler(async (): Promise<void> => {
  const session = await readSession();
  if (session) {
    // Revoke server-side first so the token dies even if the browser keeps the cookie.
    try {
      await businessApi<{ signed_out: boolean }>("/api/v1/auth/logout", {
        method: "POST",
        body: {},
      });
    } catch {
      /* already expired or backend down — clearing the cookie is still correct */
    }
  }
  clearSessionCookie();
});
