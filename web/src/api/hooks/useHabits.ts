"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "../client";
import { qk } from "../keys";
import { unwrap } from "../result";

/** Habits, active by default — ended and archived ones are opt-in. */
export function useHabits(include?: string[]) {
  return useQuery({
    queryKey: [...qk.habits(), include ?? []],
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/habits", { params: { query: { include: include ?? null } } }),
        "GET /habits",
      ),
  });
}
