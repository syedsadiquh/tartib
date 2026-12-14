"use client";

import {
  browserSupportsWebAuthn,
  startAuthentication,
  startRegistration,
  type PublicKeyCredentialCreationOptionsJSON,
  type PublicKeyCredentialRequestOptionsJSON,
} from "@simplewebauthn/browser";
import { api } from "@/api/client";
import { unwrap } from "@/api/result";

/**
 * Passkey flows (WEB-05).
 *
 * The server mints the challenge and verifies the assertion; the browser only
 * runs the WebAuthn ceremony. The options endpoints answer with the raw
 * `PublicKeyCredential*OptionsJSON` object (the generated schema types it as an
 * open map because it is the library's shape, not ours), so the cast happens
 * here, next to the call that consumes it.
 *
 * The challenge travels in a short-lived cookie the API sets on the options
 * call; nothing here has to carry it.
 */

export function passkeysSupported(): boolean {
  return typeof window !== "undefined" && browserSupportsWebAuthn();
}

/** Sign in with an existing passkey. Resolves with the signed-in owner. */
export async function signInWithPasskey() {
  const options = unwrap(
    await api.POST("/api/v1/auth/passkey/login/options"),
    "POST /auth/passkey/login/options",
  );

  const credential = await startAuthentication({
    optionsJSON: options as unknown as PublicKeyCredentialRequestOptionsJSON,
  });

  return unwrap(
    await api.POST("/api/v1/auth/passkey/login/verify", {
      body: { credential: credential as unknown as Record<string, unknown> },
    }),
    "POST /auth/passkey/login/verify",
  );
}

/** Add this device as a passkey for the signed-in owner. */
export async function registerPasskey(name: string) {
  const options = unwrap(
    await api.POST("/api/v1/auth/passkey/register/options"),
    "POST /auth/passkey/register/options",
  );

  const credential = await startRegistration({
    optionsJSON: options as unknown as PublicKeyCredentialCreationOptionsJSON,
  });

  return unwrap(
    await api.POST("/api/v1/auth/passkey/register/verify", {
      body: { credential: credential as unknown as Record<string, unknown>, name },
    }),
    "POST /auth/passkey/register/verify",
  );
}

/** A readable default name for the passkey being created. */
export function deviceName(): string {
  if (typeof navigator === "undefined") return "This device";
  const platform = navigator.platform || "This device";
  return platform.length > 40 ? "This device" : platform;
}
