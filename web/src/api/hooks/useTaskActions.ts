"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../client";
import { qk } from "../keys";
import { unwrap } from "../result";
import type { components } from "../schema";
import { useAnnounceUndo, useRefreshSchedule } from "./useUndo";

/**
 * Task actions (TSK-8, TSK-3).
 *
 * Two of these are optimistic because the result is arithmetic the client can do
 * exactly: ticking a subtask moves `logged_min` by that subtask's weight, and
 * logging minutes adds to it. The state change is not — TSK-4 settles `done` /
 * `partial` / `in_progress` from what remains and whether a block covers now, so
 * guessing it would flash a wrong word.
 *
 * Every action returns a 15-second undo token; `useAnnounceUndo` turns it into
 * the toast and refreshes the schedule if the user takes it.
 */

type Task = components["schemas"]["TaskOut"];

export function useToggleSubtask() {
  const queryClient = useQueryClient();
  const announce = useAnnounceUndo();
  const refresh = useRefreshSchedule();

  return useMutation({
    mutationFn: async (input: { taskId: string; subtaskId: string }) =>
      unwrap(
        await api.POST("/api/v1/tasks/{task_id}/subtasks/{subtask_id}/toggle", {
          params: { path: { task_id: input.taskId, subtask_id: input.subtaskId } },
        }),
        "POST /tasks/{id}/subtasks/{id}/toggle",
      ),

    onMutate: async (input) => {
      const key = qk.task(input.taskId);
      await queryClient.cancelQueries({ queryKey: key });
      const previous = queryClient.getQueryData<Task>(key);

      if (previous) {
        const subtask = previous.subtasks.find((row) => row.id === input.subtaskId);
        if (subtask) {
          const delta = subtask.done ? -subtask.weight_min : subtask.weight_min;
          const nextLogged = Math.min(
            previous.est_min ?? Number.POSITIVE_INFINITY,
            Math.max(0, previous.logged_min + delta),
          );
          queryClient.setQueryData<Task>(key, {
            ...previous,
            logged_min: nextLogged,
            subtasks: previous.subtasks.map((row) =>
              row.id === input.subtaskId ? { ...row, done: !row.done } : row,
            ),
          });
        }
      }

      return { previous };
    },

    onError: (_error, input, context) => {
      // Put the snapshot back: a tick that did not happen must not look ticked.
      if (context?.previous) queryClient.setQueryData(qk.task(input.taskId), context.previous);
    },

    onSuccess: (data) => {
      queryClient.setQueryData(qk.task(data.task.id), data.task);
      refresh([qk.tasks(), qk.task(data.task.id)]);
      announce(data.undo);
    },
  });
}

export function useLogProgress() {
  const queryClient = useQueryClient();
  const announce = useAnnounceUndo();
  const refresh = useRefreshSchedule();

  return useMutation({
    mutationFn: async (input: { taskId: string; minutes?: number; done?: boolean }) =>
      unwrap(
        await api.POST("/api/v1/tasks/{task_id}/progress", {
          params: { path: { task_id: input.taskId } },
          body: { minutes: input.minutes ?? null, done: input.done ?? null },
        }),
        "POST /tasks/{id}/progress",
      ),

    onMutate: async (input) => {
      const key = qk.task(input.taskId);
      await queryClient.cancelQueries({ queryKey: key });
      const previous = queryClient.getQueryData<Task>(key);

      if (previous && typeof input.minutes === "number") {
        queryClient.setQueryData<Task>(key, {
          ...previous,
          logged_min: Math.min(
            previous.est_min ?? Number.POSITIVE_INFINITY,
            Math.max(0, previous.logged_min + input.minutes),
          ),
        });
      }

      return { previous };
    },

    onError: (_error, input, context) => {
      if (context?.previous) queryClient.setQueryData(qk.task(input.taskId), context.previous);
    },

    onSuccess: (data) => {
      queryClient.setQueryData(qk.task(data.task.id), data.task);
      refresh([qk.tasks(), qk.task(data.task.id)]);
      announce(data.undo);
    },
  });
}

export function useSetTaskState() {
  const queryClient = useQueryClient();
  const announce = useAnnounceUndo();
  const refresh = useRefreshSchedule();

  return useMutation({
    mutationFn: async (input: {
      taskId: string;
      state: "done" | "skipped" | "backlog" | "inbox";
    }) =>
      unwrap(
        await api.POST("/api/v1/tasks/{task_id}/state", {
          params: { path: { task_id: input.taskId } },
          body: { state: input.state },
        }),
        "POST /tasks/{id}/state",
      ),

    onSuccess: (data) => {
      queryClient.setQueryData(qk.task(data.task.id), data.task);
      refresh([qk.tasks(), qk.task(data.task.id)]);
      announce(data.undo);
    },
  });
}

/**
 * Soft-delete a task (the row's Delete action). The server returns an undo
 * token that restores it; the toast carries the server's own label.
 */
export function useDeleteTask() {
  const announce = useAnnounceUndo();
  const refresh = useRefreshSchedule();

  return useMutation({
    mutationFn: async (input: { taskId: string }) =>
      unwrap(
        await api.DELETE("/api/v1/tasks/{task_id}", {
          params: { path: { task_id: input.taskId } },
        }),
        "DELETE /tasks/{id}",
      ),
    onSuccess: (data, input) => {
      refresh([qk.tasks(), qk.task(input.taskId)]);
      announce(data.undo);
    },
  });
}

/**
 * Create a task from the capture sheet. Missing est/priority/calendar are
 * allowed: the task lands in the inbox with gates the list screen surfaces.
 */
export function useCreateTask() {
  const queryClient = useQueryClient();
  const refresh = useRefreshSchedule();

  return useMutation({
    mutationFn: async (body: components["schemas"]["TaskIn"]) =>
      unwrap(await api.POST("/api/v1/tasks", { body }), "POST /tasks"),
    onSuccess: (data) => {
      // Create returns the task itself (no undo envelope); the sheet closes
      // and the refreshed lists show the new row in the inbox.
      queryClient.setQueryData(qk.task(data.id), data);
      refresh([qk.tasks(), qk.task(data.id)]);
    },
  });
}

/**
 * Edit a task's properties (the detail drawer's save-on-change fields).
 * Only the fields sent are applied server-side; explicit nulls clear.
 */
export function usePatchTask() {
  const queryClient = useQueryClient();
  const refresh = useRefreshSchedule();

  return useMutation({
    mutationFn: async (input: { taskId: string; body: components["schemas"]["TaskPatch"] }) =>
      unwrap(
        await api.PATCH("/api/v1/tasks/{task_id}", {
          params: { path: { task_id: input.taskId } },
          body: input.body,
        }),
        "PATCH /tasks/{id}",
      ),
    onSuccess: (data) => {
      queryClient.setQueryData(qk.task(data.id), data);
      refresh([qk.tasks(), qk.task(data.id)]);
    },
  });
}
