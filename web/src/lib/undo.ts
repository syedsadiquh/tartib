import { toast } from "sonner";

/**
 * Undo (plan 07 §5). Every mutation that can be taken back answers with an
 * `undo` token; the toast is the only place the user can reach it, and it
 * expires, so the offer has to disappear when the token does — an "Undo" button
 * that 409s is worse than no button.
 */

export type UndoToken = {
  token: string;
  /** ISO timestamp. */
  expires_at: string;
};

/** How long the offer stays on screen when the token lives at least that long. */
export const UNDO_TOAST_DURATION = 10_000;

type Pending = { token: string; label: string; expiresAt: number; onUndone?: () => void };

/**
 * The most recent live undo, so `⌘Z` can reach it. Module state on purpose: the
 * shortcut belongs to the shell, the token belongs to whichever mutation
 * produced it, and neither should have to pass through a prop chain.
 */
let latest: Pending | null = null;

export function pendingUndo(): Pending | null {
  if (latest && latest.expiresAt <= Date.now()) {
    latest = null;
  }
  return latest;
}

/** Test seam: forget the pending undo between cases. */
export function resetPendingUndo(): void {
  latest = null;
}

export async function undoRequest(
  token: string,
  fetchImpl: typeof fetch = fetch,
): Promise<boolean> {
  const response = await fetchImpl(`/api/v1/undo/${encodeURIComponent(token)}`, {
    method: "POST",
    credentials: "same-origin",
  });
  return response.ok;
}

/**
 * Show an undo offer for a mutation that just landed.
 *
 * The toast lifetime is clamped to the token's own lifetime: if the API says the
 * undo dies in three seconds, offering it for ten would hand the user a button
 * that fails.
 */
export function toastUndo(label: string, undo: UndoToken, onUndone?: () => void): void {
  const expiresAt = Date.parse(undo.expires_at);
  const remaining = Number.isFinite(expiresAt) ? expiresAt - Date.now() : UNDO_TOAST_DURATION;
  const duration = Math.max(0, Math.min(UNDO_TOAST_DURATION, remaining));

  latest = { token: undo.token, label, expiresAt, onUndone };

  if (duration === 0) return;

  toast(label, {
    duration,
    action: {
      label: "Undo",
      onClick: async () => {
        const ok = await undoRequest(undo.token);
        if (!ok) {
          toast("That change can no longer be undone");
          return;
        }
        if (latest?.token === undo.token) latest = null;
        onUndone?.();
        toast("Undone");
      },
    },
  });
}

/** `⌘Z` / `Ctrl+Z`: undo the most recent change still inside its window. */
export async function undoLast(): Promise<boolean> {
  const pending = pendingUndo();
  if (!pending) return false;
  const ok = await undoRequest(pending.token);
  if (ok) {
    latest = null;
    pending.onUndone?.();
    toast("Undone");
  }
  return ok;
}
