"use client";

import { useQueryClient, type QueryKey } from "@tanstack/react-query";
import { useCallback } from "react";
import { toastUndo } from "@/lib/undo";
import { affectedByScheduleChange } from "../keys";

/** The undo token every mutating endpoint returns (`UndoOut`). */
export type UndoOut = { token: string; label: string; expires_at: string };

/**
 * Show the undo offer for a mutation that just landed, and refresh what it
 * touched when the user takes it.
 *
 * The label comes from the server: the API knows what it actually did ("Moved
 * Asr to 18:10"), and a client-side label would drift from the write it claims
 * to describe. `toastUndo` clamps the offer to the token's own lifetime, which
 * for these actions is 15 seconds.
 */
export function useAnnounceUndo() {
  const queryClient = useQueryClient();

  return useCallback(
    (undo: UndoOut, extraKeys: QueryKey[] = []) => {
      const keys = [...affectedByScheduleChange(), ...extraKeys];
      toastUndo(undo.label, undo, () => {
        for (const key of keys) void queryClient.invalidateQueries({ queryKey: key });
      });
    },
    [queryClient],
  );
}

/** Invalidate the derived views plus whatever else a mutation names. */
export function useRefreshSchedule() {
  const queryClient = useQueryClient();

  return useCallback(
    (extraKeys: QueryKey[] = []) => {
      for (const key of [...affectedByScheduleChange(), ...extraKeys]) {
        void queryClient.invalidateQueries({ queryKey: key });
      }
    },
    [queryClient],
  );
}
