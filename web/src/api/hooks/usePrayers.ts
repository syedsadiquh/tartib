"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "../client";
import { qk } from "../keys";
import { unwrap } from "../result";

/**
 * Prayers for a day, and for the week.
 *
 * The day is part of the key and is passed to the server: prayer times are
 * computed from the mosque's location for that local date, so there is nothing to
 * derive on the client and nothing to cache across days.
 */
export function usePrayers(date?: string) {
  return useQuery({
    queryKey: qk.prayers(date ?? "today"),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/prayers", { params: { query: { date: date ?? null } } }),
        "GET /prayers",
      ),
  });
}

export function usePrayersWeek() {
  return useQuery({
    queryKey: [...qk.all, "prayers", "week"],
    queryFn: async () => unwrap(await api.GET("/api/v1/prayers/week"), "GET /prayers/week"),
  });
}
