"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "../client";
import { qk } from "../keys";
import { unwrap } from "../result";

/**
 * The two schedule views. Today and the week are both derived server-side from
 * the same plan, so a change invalidates both (see `affectedByScheduleChange`) —
 * the client never recomputes the schedule itself.
 */

export function useToday(options?: { proposals?: boolean }) {
  return useQuery({
    queryKey: [...qk.today(), options?.proposals ?? false] as const,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/today", {
          params: { query: { proposals: options?.proposals } },
        }),
        "GET /today",
      ),
  });
}

/**
 * A week starting at `from` (an ISO day in the settings zone). `from` is part of
 * the key, so moving to next week is a separate cache entry rather than a
 * refetch of the one the user was just reading.
 */
export function useWeek(from?: string, options?: { proposals?: boolean }) {
  return useQuery({
    queryKey: [...qk.week(from ?? "current"), options?.proposals ?? false],
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/week", {
          params: { query: { from: from ?? null, proposals: options?.proposals } },
        }),
        "GET /week",
      ),
  });
}
