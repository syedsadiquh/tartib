"use client";

import { useMutation } from "@tanstack/react-query";
import { api } from "../client";
import { qk } from "../keys";
import { unwrap } from "../result";
import { useAnnounceUndo, useRefreshSchedule } from "./useUndo";

/**
 * Habit actions (HAB-6, HAB-7).
 *
 * Not optimistic. A tick can end the habit, extend a streak, reset a skip counter
 * and change the occurrence's state — the server owns that arithmetic, and a
 * guessed `done` would flash the wrong streak before correcting itself. The write
 * is one tap and the response is fast; correctness is worth the round trip here.
 */

export function useLogHabit() {
  const refresh = useRefreshSchedule();
  const announce = useAnnounceUndo();

  return useMutation({
    mutationFn: async (input: {
      habitId: string;
      date?: string;
      minutes?: number;
      done?: boolean;
    }) =>
      unwrap(
        await api.POST("/api/v1/habits/{habit_id}/log", {
          params: { path: { habit_id: input.habitId } },
          body: {
            date: input.date ?? null,
            minutes: input.minutes ?? null,
            done: input.done ?? null,
          },
        }),
        "POST /habits/{id}/log",
      ),

    onSuccess: (data) => {
      refresh([qk.habits(), qk.habit(data.habit.id)]);
      announce(data.undo);
    },
  });
}

export function useSkipHabit() {
  const refresh = useRefreshSchedule();
  const announce = useAnnounceUndo();

  return useMutation({
    mutationFn: async (input: { habitId: string; scope: "today" | "until"; until?: string }) =>
      unwrap(
        await api.POST("/api/v1/habits/{habit_id}/skip", {
          params: { path: { habit_id: input.habitId } },
          body: { scope: input.scope, until: input.until ?? null },
        }),
        "POST /habits/{id}/skip",
      ),

    onSuccess: (data) => {
      // The skip response names the dates it skipped, not the habit — refresh the
      // list rather than patch one habit's cache.
      refresh([qk.habits()]);
      announce(data.undo);
    },
  });
}
