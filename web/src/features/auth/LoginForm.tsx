"use client";

import { useState, useSyncExternalStore } from "react";
import { Fingerprint, Mail } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { api } from "@/api/client";
import { unwrap } from "@/api/result";
import { Button } from "@/design/components";
import { passkeysSupported, signInWithPasskey } from "@/lib/passkey";
import { useNavigate } from "@/shell/useNavigate";

/**
 * `/login` (WEB-05).
 *
 * Two ways in, in the order the plan gives them: a magic link for the ordinary
 * case, a passkey for the device that has one. The email step always lands on
 * "Check your inbox" — the endpoint answers 202 whether or not the address is
 * the owner's, and a form that says "no such user" would undo that.
 */

type Step = "email" | "sent";

/**
 * Whether this browser can do WebAuthn.
 *
 * `browserSupportsWebAuthn` touches `window`, so it cannot be read during the
 * server render; `useSyncExternalStore` gives the server a `false` snapshot and
 * the client the real answer without a setState-in-effect (which would render
 * the button a beat late and trip the lint rule about cascading renders).
 */
const noSubscribe = () => () => {};
function usePasskeysSupported(): boolean {
  return useSyncExternalStore(noSubscribe, passkeysSupported, () => false);
}

export function LoginForm() {
  const navigate = useNavigate();
  const params = useSearchParams();
  const next = params.get("next") || "/today";

  const [step, setStep] = useState<Step>("email");
  const [email, setEmail] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<"link" | "passkey" | null>(null);
  const supported = usePasskeysSupported();

  const sendLink = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setBusy("link");
    try {
      unwrap(
        await api.POST("/api/v1/auth/magic-link", { body: { email: email.trim() } }),
        "POST /auth/magic-link",
      );
      setStep("sent");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not send the link.");
    } finally {
      setBusy(null);
    }
  };

  const usePasskey = async () => {
    setError(null);
    setBusy("passkey");
    try {
      await signInWithPasskey();
      // A full replace, not a push: the login screen must not stay in history.
      navigate(next);
    } catch (cause) {
      // A cancelled ceremony is not an error worth a red box.
      if (cause instanceof Error && cause.name === "NotAllowedError") return;
      setError(cause instanceof Error ? cause.message : "Passkey sign-in failed.");
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="w-full max-w-sm" data-testid="login-form">
      <div className="mb-8 text-center">
        <p aria-hidden className="text-2xl text-amber">
          ◈
        </p>
        <h1 className="mt-2 text-headline-md font-semibold tracking-tight">Tartib</h1>
        <p className="mt-1 text-body-sm text-muted">Your calendar, planned around prayer.</p>
      </div>

      {step === "email" ? (
        <form onSubmit={sendLink} className="flex flex-col gap-3">
          <label className="flex flex-col gap-1.5">
            <span className="text-label-sm text-muted">Email</span>
            <span className="flex items-center gap-2 rounded-control border border-hairline bg-surface-1 px-3">
              <Mail aria-hidden className="size-4 text-faint" />
              <input
                type="email"
                required
                autoComplete="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="you@example.com"
                className="h-10 w-full bg-transparent text-body-sm outline-none placeholder:text-faint"
              />
            </span>
          </label>

          <Button type="submit" loading={busy === "link"} className="w-full justify-center">
            Send magic link
          </Button>

          {supported && (
            <>
              <div className="my-1 flex items-center gap-3 text-label-sm text-faint">
                <span className="h-px flex-1 bg-hairline" />
                or
                <span className="h-px flex-1 bg-hairline" />
              </div>
              <Button
                variant="secondary"
                onClick={usePasskey}
                loading={busy === "passkey"}
                icon={<Fingerprint aria-hidden className="size-4" />}
                className="w-full justify-center"
              >
                Sign in with a passkey
              </Button>
            </>
          )}
        </form>
      ) : (
        <div className="text-center" data-testid="login-sent">
          <h2 className="text-title-sm font-semibold">Check your inbox</h2>
          <p className="mt-2 text-body-sm text-muted">
            We sent a sign-in link to <span className="text-ink">{email}</span>. It works once, for
            15 minutes.
          </p>
          <Button
            variant="ghost"
            className="mt-4"
            onClick={() => {
              setStep("email");
              setError(null);
            }}
          >
            Use a different address
          </Button>
        </div>
      )}

      {error && (
        <p role="alert" className="mt-4 text-center text-body-sm text-error">
          {error}
        </p>
      )}
    </div>
  );
}
