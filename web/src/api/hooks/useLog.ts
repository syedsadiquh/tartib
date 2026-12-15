"use client";

import { useInfiniteQuery, useMutation } from "@tanstack/react-query";
import { api } from "../client";
import { qk } from "../keys";
import { unwrap } from "../result";
import { useRefreshSchedule } from "./useUndo";
import type { components } from "../schema";

/**
 * Engine log hooks (WEB-22): cursor-paged `GET /log` with server-side
 * category/actor/range filters, and the undo-token post a log row's Undo
 * button spends.
 */
export type EngineLogItem = components["schemas"]["EngineLogItemOut"];
export type LogActor = "any" | "user" | "agent" | "engine";

export type LogFilters = {
  category?: string;
  actor: LogActor;
  from: string;
  to: string;
};

export function useEngineLog(filters: LogFilters) {
  return useInfiniteQuery({
    queryKey: [...qk.all, "log", filters] as const,
    initialPageParam: undefined as string | undefined,
    queryFn: async ({ pageParam }) =>
      unwrap(
        await api.GET("/api/v1/log", {
          params: {
            query: {
              category: filters.category,
              actor: filters.actor,
              from: filters.from,
              to: filters.to,
              cursor: pageParam,
              limit: 50,
            },
          },
        }),
        "GET /log",
      ),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
}

export function useUndoToken() {
  const refresh = useRefreshSchedule();
  return useMutation({
    mutationFn: async (token: string) =>
      unwrap(
        await api.POST("/api/v1/undo/{token}", { params: { path: { token } } }),
        "POST /undo/{token}",
      ),
    onSuccess: () => refresh(),
  });
}
