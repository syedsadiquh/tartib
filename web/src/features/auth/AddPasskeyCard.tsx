"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useState, useSyncExternalStore } from "react";
import { Fingerprint, X } from "lucide-react";
import { toast } from "sonner";
import { useMe } from "@/api/hooks/useMe";
import { qk } from "@/api/keys";
import { Button } from "@/design/components";
import { deviceName, passkeysSupported, registerPasskey } from "@/lib/passkey";

/**
 * "Add a passkey to this device" (WEB-05).
 *
 * Offered once, after the first sign-in, and only while the account has no
 * passkey yet. Dismissal is remembered locally rather than on the server: this is
 * a nudge, not a setting, and a server-side flag would need an endpoint to unset
 * it for no benefit.
 *
 * The card is mounted by the authenticated layout, so it is visible on whatever
 * screen the user lands on first; WEB-10 may narrow it to Today.
 */
const DISMISSED_KEY = "tartib.passkey-card.dismissed";

/**
 * Dismissal is an external store, not component state: it lives in
 * `localStorage`, it must survive a reload, and reading it during render is
 * what keeps the card from flashing on the server render (where storage does not
 * exist, the snapshot says "dismissed" and the card stays hidden).
 */
const dismissalListeners = new Set<() => void>();

function subscribeDismissal(onChange: () => void): () => void {
  dismissalListeners.add(onChange);
  return () => dismissalListeners.delete(onChange);
}

function readDismissed(): boolean {
  return window.localStorage.getItem(DISMISSED_KEY) === "1";
}

function dismissCard(): void {
  window.localStorage.setItem(DISMISSED_KEY, "1");
  for (const listener of dismissalListeners) listener();
}

const noSubscribe = () => () => {};

function usePasskeysSupported(): boolean {
  return useSyncExternalStore(noSubscribe, passkeysSupported, () => false);
}

export function AddPasskeyCard() {
  const { data } = useMe();
  const queryClient = useQueryClient();
  const dismissed = useSyncExternalStore(subscribeDismissal, readDismissed, () => true);
  const supported = usePasskeysSupported();
  const [busy, setBusy] = useState(false);

  if (!data || data.has_passkey || dismissed || !supported) return null;

  const add = async () => {
    setBusy(true);
    try {
      await registerPasskey(deviceName());
      await queryClient.invalidateQueries({ queryKey: qk.me() });
      toast.success("Passkey added — you can sign in without email now");
    } catch (cause) {
      if (cause instanceof Error && cause.name === "NotAllowedError") return; // cancelled
      toast.error(cause instanceof Error ? cause.message : "Could not add a passkey.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      data-testid="add-passkey-card"
      className="mx-5 mt-4 flex items-center gap-3 rounded-card border border-hairline bg-surface-1 px-4 py-3"
    >
      <Fingerprint aria-hidden className="size-5 shrink-0 text-amber" />
      <div className="min-w-0 flex-1">
        <p className="text-body-sm font-medium">Add a passkey to this device</p>
        <p className="mt-0.5 text-label-sm text-muted">
          Sign in with Face ID or a fingerprint instead of waiting for an email.
        </p>
      </div>
      <Button size="sm" className="shrink-0" loading={busy} onClick={add}>
        Add passkey
      </Button>
      <button
        type="button"
        aria-label="Dismiss"
        onClick={dismissCard}
        className="shrink-0 rounded-control p-1 text-faint hover:text-ink"
      >
        <X aria-hidden className="size-4" />
      </button>
    </div>
  );
}
