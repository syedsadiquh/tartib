"use client";

import { useMutation } from "@tanstack/react-query";
import { api } from "../client";
import { unwrap } from "../result";
import { useAnnounceUndo, useRefreshSchedule } from "./useUndo";

/**
 * Placement progress (the Today screen's +15m/+30m gesture).
 *
 * The server owns the arithmetic — logging minutes against a block can flip a
 * task chunk between `partial` and `done` — so this waits for the response,
 * refreshes the derived views and offers the server's own undo label.
 */
export function usePlacementProgress() {
  const refresh = useRefreshSchedule();
  const announce = useAnnounceUndo();

  return useMutation({
    mutationFn: async (input: { placementId: string; minutes: 15 | 30 }) =>
      unwrap(
        await api.POST("/api/v1/placements/{placement_id}/progress", {
          params: { path: { placement_id: input.placementId } },
          body: { minutes: input.minutes },
        }),
        "POST /placements/{id}/progress",
      ),
    onSuccess: (data) => {
      refresh();
      announce(data.undo);
    },
  });
}

/**
 * Move a placement to a new start (drag on the week grid, "Pin time" in the
 * task drawer). Moving pins server-side; the response carries the undo token.
 */
export function useMovePlacement() {
  const refresh = useRefreshSchedule();
  const announce = useAnnounceUndo();

  return useMutation({
    mutationFn: async (input: { placementId: string; start: string; end?: string | null }) =>
      unwrap(
        await api.POST("/api/v1/placements/{placement_id}/move", {
          params: { path: { placement_id: input.placementId } },
          body: { start: input.start, end: input.end ?? null },
        }),
        "POST /placements/{id}/move",
      ),
    onSuccess: (data) => {
      refresh();
      if ("undo" in data && data.undo) announce(data.undo);
    },
  });
}

/**
 * Create a placement by dropping an unscheduled task on the grid. The server
 * pins it and returns the undo token with its own label.
 */
export function useCreatePlacement() {
  const refresh = useRefreshSchedule();
  const announce = useAnnounceUndo();

  return useMutation({
    mutationFn: async (input: { taskId?: string; habitId?: string; start: string; end: string }) =>
      unwrap(
        await api.POST("/api/v1/placements", {
          body: {
            task_id: input.taskId ?? null,
            habit_id: input.habitId ?? null,
            start: input.start,
            end: input.end,
          },
        }),
        "POST /placements",
      ),
    onSuccess: (data) => {
      refresh();
      if ("undo" in data && data.undo) announce(data.undo);
    },
  });
}

/** Unpin a placement (the block menu's Unpin action). */
export function useUnpinPlacement() {
  const refresh = useRefreshSchedule();
  const announce = useAnnounceUndo();

  return useMutation({
    mutationFn: async (input: { placementId: string }) =>
      unwrap(
        await api.POST("/api/v1/placements/{placement_id}/unpin", {
          params: { path: { placement_id: input.placementId } },
        }),
        "POST /placements/{id}/unpin",
      ),
    onSuccess: (data) => {
      refresh();
      if ("undo" in data && data.undo) announce(data.undo);
    },
  });
}
