"use client";

import { useMutation } from "@tanstack/react-query";
import { api } from "../client";
import { qk } from "../keys";
import { unwrap } from "../result";
import { useAnnounceUndo, useRefreshSchedule } from "./useUndo";

/**
 * Prayer actions (BE-12). Marking a prayer prayed truncates its block and queues
 * a replan; moving a qada block earlier pins it. Both write to Google Calendar
 * through the shared writer, so neither is optimistic — the calendar is the
 * source of truth and the response is what the block actually became.
 */

export function useMarkPrayed() {
  const refresh = useRefreshSchedule();
  const announce = useAnnounceUndo();

  return useMutation({
    mutationFn: async (input: { prayerId: string; at?: string; date?: string }) =>
      unwrap(
        await api.POST("/api/v1/prayers/{prayer_id}/prayed", {
          params: { path: { prayer_id: input.prayerId } },
          body: { at: input.at ?? null },
        }),
        "POST /prayers/{id}/prayed",
      ),

    onSuccess: (data, input) => {
      refresh([qk.prayers(input.date ?? "today"), qk.prayersWeek()]);
      announce(data.undo);
    },
  });
}

export function useMoveQada() {
  const refresh = useRefreshSchedule();
  const announce = useAnnounceUndo();

  return useMutation({
    mutationFn: async (input: { prayerId: string; date?: string; target: string }) =>
      unwrap(
        await api.POST("/api/v1/prayers/{prayer_id}/move", {
          params: { path: { prayer_id: input.prayerId } },
          body: { start: input.target },
        }),
        "POST /prayers/{id}/move",
      ),

    onSuccess: (data, input) => {
      refresh([qk.prayers(input.date ?? "today"), qk.prayersWeek()]);
      announce(data.undo);
    },
  });
}
