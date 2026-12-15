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
