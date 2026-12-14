"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "../client";
import { qk } from "../keys";
import { unwrap } from "../result";

/** Entity history for the task drawer and the engine log (`GET /activity`). */
export function useActivity(entityType?: string, entityId?: string) {
  return useQuery({
    queryKey: [...qk.all, "activity", entityType ?? "", entityId ?? ""] as const,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/activity", {
          params: { query: { entity_type: entityType ?? null, entity_id: entityId ?? null } },
        }),
        "GET /activity",
      ),
    enabled: Boolean(entityType || entityId),
  });
}
