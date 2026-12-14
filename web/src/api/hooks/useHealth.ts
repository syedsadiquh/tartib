"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "../client";
import { qk } from "../keys";
import { unwrap } from "../result";

/**
 * `GET /health` (F-07): the backend's own version and the commit it was built
 * from. Not to be confused with `/version`, which is the *data* version the live
 * refresh polls (D-29).
 *
 * A health answer is never worth caching — a deploy that lands while the tab is
 * open is exactly what the mismatch banner exists to notice — but it is also not
 * worth polling, so it refreshes on focus like any other query.
 */
export function useHealth() {
  return useQuery({
    queryKey: qk.health(),
    queryFn: async () => unwrap(await api.GET("/api/v1/health"), "GET /health"),
    staleTime: 60_000,
  });
}
