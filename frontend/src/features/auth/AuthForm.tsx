"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useRef, useState } from "react";

import { ApiError, apiPost, errorMessage, fieldErrors } from "@/lib/api";

import { Turnstile } from "./Turnstile";
import { primaryButtonClass } from "@/components/buttonClass";

const COPY = {
  register: {
    title: "Create your account",
    submit: "Create account",
    pending: "Creating account…",
    otherHref: "/login",
    otherLabel: "Already have an account? Sign in",
  },
  login: {
    title: "Sign in",
    submit: "Sign in",
    pending: "Signing in…",
    otherHref: "/register",
    otherLabel: "New here? Create an account",
  },
} as const;

type Errors = { form?: string; email?: string; password?: string; terms?: string };

const TERMS_REQUIRED =
  "Confirm that you are 18 or older, outside the EEA, UK and Switzerland, and accept the Terms and Privacy Policy.";

// The server asks for the human check on login after repeated failures.
const CAPTCHA_CODES = new Set(["captcha_required", "captcha_failed"]);

function toErrors(error: unknown): Errors {
  const { email, password, accept_terms: terms } = fieldErrors(error);
  return email || password || terms ? { email, password, terms } : { form: errorMessage(error) };
}

export function AuthForm({ mode }: { mode: "register" | "login" }) {
  const copy = COPY[mode];
  const router = useRouter();
  const [errors, setErrors] = useState<Errors>({});
  const [pending, setPending] = useState(false);
  const inFlight = useRef(false); // set synchronously, so a double click cannot submit twice
  // Signup always needs the human check; login only once the server asks for it.
  const [needsCheck, setNeedsCheck] = useState(mode === "register");
  const [token, setToken] = useState<string | null>(null);
  const [checkKey, setCheckKey] = useState(0);
  const waiting = needsCheck && !token;
  const termsBox = useRef<HTMLInputElement>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (inFlight.current || waiting) return;
    inFlight.current = true;
    const form = new FormData(event.currentTarget);
    const accepted = form.get("accept_terms") === "on";
    if (mode === "register" && !accepted) {
      setErrors({ terms: TERMS_REQUIRED });
      termsBox.current?.focus();
      inFlight.current = false;
      return;
    }
    setPending(true);
    setErrors({});
    try {
      await apiPost(`/auth/${mode}`, {
        email: form.get("email"),
        password: form.get("password"),
        ...(needsCheck ? { captcha_token: token } : {}),
        ...(mode === "register" ? { accept_terms: accepted } : {}),
      });
      router.replace("/dashboard");
    } catch (error) {
      // Only re-enabled on failure: after a success the form stays off until the page changes.
      setErrors(toErrors(error));
      if (needsCheck) setCheckKey((key) => key + 1); // a token is good for one request
      if (error instanceof ApiError && CAPTCHA_CODES.has(error.code)) setNeedsCheck(true);
      inFlight.current = false;
      setPending(false);
    }
  }

  return (
    // method="post" keeps the password out of the URL if the form is submitted before hydration.
    <form method="post" onSubmit={submit} noValidate className="flex flex-col gap-5">
      <h1 className="text-2xl font-semibold tracking-tight">{copy.title}</h1>
      {errors.form && (
        <p role="alert" className="rounded-md bg-danger-soft px-3 py-2 text-sm text-danger">
          {errors.form}
        </p>
      )}
      <label className="flex flex-col gap-1.5 text-sm font-medium">
        Email
        <input
          name="email"
          type="email"
          autoComplete="email"
          aria-invalid={Boolean(errors.email)}
          aria-describedby={errors.email ? "email-error" : undefined}
          className="rounded-md border px-3 py-2 text-base font-normal"
        />
      </label>
      {errors.email && (
        <p id="email-error" role="alert" className="-mt-3 text-sm text-danger">
          {errors.email}
        </p>
      )}
      <label className="flex flex-col gap-1.5 text-sm font-medium">
        Password
        <input
          name="password"
          type="password"
          autoComplete={mode === "register" ? "new-password" : "current-password"}
          aria-invalid={Boolean(errors.password)}
          aria-describedby={errors.password ? "password-error" : undefined}
          className="rounded-md border px-3 py-2 text-base font-normal"
        />
      </label>
      {mode === "register" && (
        <p className="-mt-3 text-xs text-muted">Use 12 to 128 characters.</p>
      )}
      {errors.password && (
        <p id="password-error" role="alert" className="-mt-3 text-sm text-danger">
          {errors.password}
        </p>
      )}
      {mode === "register" && (
        <>
          <label className="flex items-start gap-2.5 text-sm text-muted">
            <input
              ref={termsBox}
              name="accept_terms"
              type="checkbox"
              className="mt-1"
              aria-required="true"
              onChange={(event) => {
                if (event.target.checked) setErrors((current) => ({ ...current, terms: undefined }));
              }}
              aria-invalid={Boolean(errors.terms)}
              aria-describedby={errors.terms ? "terms-error" : undefined}
            />
            <span>
              I am 18 or older, I am not in the EEA, the UK or Switzerland, and I accept the{" "}
              <Link href="/terms" target="_blank" className="underline">
                Terms of Use
              </Link>{" "}
              and the{" "}
              <Link href="/privacy" target="_blank" className="underline">
                Privacy Policy
              </Link>
              .
            </span>
          </label>
          {errors.terms && (
            <p id="terms-error" role="alert" className="-mt-3 text-sm text-danger">
              {errors.terms}
            </p>
          )}
        </>
      )}
      {needsCheck && (
        <>
          <Turnstile
            action={mode === "register" ? "signup" : "login"}
            resetKey={checkKey}
            onToken={setToken}
          />
          <p className="text-xs text-muted" aria-live="polite">
            {waiting ? "Waiting for the human check to finish…" : ""}
          </p>
        </>
      )}
      <button
        type="submit"
        disabled={pending || waiting}
        className={`${primaryButtonClass} self-stretch py-2.5`}
      >
        {pending ? copy.pending : copy.submit}
      </button>
      <Link href={copy.otherHref} className="self-center text-sm text-muted underline hover:text-fg">
        {copy.otherLabel}
      </Link>
    </form>
  );
}
