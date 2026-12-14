"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "../client";
import { qk, type TasksFilters } from "../keys";
import { unwrap } from "../result";

/**
 * Task lists and a single task.
 *
 * The list's filters map onto the API's own query parameters rather than being
 * applied in the browser: the server already sorts newest-first and returns the
 * tab counters, and a client-side filter would disagree with those counts the
 * moment the list is longer than one page.
 */

function toQuery(filters: TasksFilters) {
  return {
    q: filters.q ?? null,
    // `tab` in the UI is a state filter on the server.
    state: filters.status ? [filters.status] : null,
    subject: filters.category ?? null,
  };
}

export function useTasks(filters: TasksFilters = {}) {
  return useQuery({
    queryKey: qk.tasks(filters),
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/tasks", { params: { query: toQuery(filters) } }), "GET /tasks"),
  });
}

export function useTask(id: string | undefined) {
  return useQuery({
    queryKey: qk.task(id ?? ""),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/tasks/{task_id}", { params: { path: { task_id: id! } } }),
        "GET /tasks/{id}",
      ),
    // A drawer opened from a list already has the summary; this fills the rest.
    enabled: Boolean(id),
  });
}
