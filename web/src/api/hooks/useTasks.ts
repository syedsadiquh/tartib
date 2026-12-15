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
  const query: {
    q: string | null;
    state: string[] | null;
    subject: string | null;
    flagged?: boolean;
    created_by?: string;
    auto_approved?: boolean;
    deadline_before?: string;
  } = {
    q: filters.q ?? null,
    // `tab` in the UI is a state filter on the server.
    state: filters.status ? [filters.status] : null,
    subject: filters.category ?? null,
  };
  switch (filters.tab) {
    case "inbox":
      query.state = ["inbox"];
      break;
    case "scheduled":
      query.state = ["scheduled", "in_progress", "partial"];
      break;
    case "overdue":
      query.deadline_before = new Date().toISOString();
      break;
    case "flagged":
      query.flagged = true;
      break;
    case "backlog":
      query.state = ["backlog"];
      break;
    case "done":
      query.state = ["done"];
      break;
    case "by-agent":
      query.created_by = "agent";
      break;
    case "auto-approved":
      query.auto_approved = true;
      break;
    case "mine":
      query.created_by = "me";
      break;
    default:
      break;
  }
  return query;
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
