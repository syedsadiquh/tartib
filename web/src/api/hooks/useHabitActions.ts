"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "../schema";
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

/** Create a habit from the editor sheet. */
export function useCreateHabit() {
  const refresh = useRefreshSchedule();
  return useMutation({
    mutationFn: async (body: components["schemas"]["HabitIn"]) =>
      unwrap(await api.POST("/api/v1/habits", { body }), "POST /habits"),
    onSuccess: (data) => {
      refresh([qk.habits(), qk.habit(data.id)]);
    },
  });
}

/** Edit a habit (the editor's save-on-change fields). */
export function usePatchHabit() {
  const queryClient = useQueryClient();
  const refresh = useRefreshSchedule();
  return useMutation({
    mutationFn: async (input: { habitId: string; body: components["schemas"]["HabitPatch"] }) =>
      unwrap(
        await api.PATCH("/api/v1/habits/{habit_id}", {
          params: { path: { habit_id: input.habitId } },
          body: input.body,
        }),
        "PATCH /habits/{id}",
      ),
    onSuccess: (data) => {
      queryClient.setQueryData(qk.habit(data.id), data);
      refresh([qk.habits(), qk.habit(data.id)]);
    },
  });
}

/** Archive a habit (delete flow) — the spec requires confirm=true. */
export function useDeleteHabit() {
  const refresh = useRefreshSchedule();
  return useMutation({
    mutationFn: async (input: { habitId: string }) =>
      unwrap(
        await api.DELETE("/api/v1/habits/{habit_id}", {
          params: { path: { habit_id: input.habitId }, query: { confirm: true } },
        }),
        "DELETE /habits/{id}",
      ),
    onSuccess: (data, input) => {
      refresh([qk.habits(), qk.habit(input.habitId)]);
      void data;
    },
  });
}

/** Reactivate an ended habit from today or tomorrow (WEB-18 dresses this up). */
export function useReactivateHabit() {
  const refresh = useRefreshSchedule();
  return useMutation({
    mutationFn: async (input: { habitId: string; start: "today" | "tomorrow" }) =>
      unwrap(
        await api.POST("/api/v1/habits/{habit_id}/reactivate", {
          params: { path: { habit_id: input.habitId } },
          body: { start: input.start },
        }),
        "POST /habits/{id}/reactivate",
      ),
    onSuccess: (data) => {
      refresh([qk.habits(), qk.habit(data.id)]);
    },
  });
}

/**
 * Preview a skip-until span (HAB-8a): what it will skip, whether it ends the
 * streak and which blocks it frees — shown before the user confirms.
 */
export function useSkipPreview(habitId: string | undefined, until: string | undefined) {
  return useQuery({
    queryKey: [...qk.habit(habitId ?? ""), "skip-preview", until ?? ""] as const,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/habits/{habit_id}/skip-preview", {
          params: { path: { habit_id: habitId! }, query: { until: until ?? null } },
        }),
        "GET /habits/{id}/skip-preview",
      ),
    enabled: Boolean(habitId && until),
  });
}
