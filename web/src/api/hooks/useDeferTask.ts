"use client";

import { useMutation } from "@tanstack/react-query";
import { api } from "../client";
import { qk } from "../keys";
import { unwrap } from "../result";
import { useAnnounceUndo, useRefreshSchedule } from "./useUndo";

/**
 * Deferring a task (WEB-06's "defer to tomorrow").
 *
 * `move_deadline` stays false: deferring means "not today", not "the deadline
 * moved" — the deadline is the user's promise and the planner works around it.
 * `replan_now` is true because the point of deferring is that the schedule
 * changes.
 */
export function useDeferTask() {
  const refresh = useRefreshSchedule();
  const announce = useAnnounceUndo();

  return useMutation({
    mutationFn: async (input: { taskId: string; until: string }) =>
      unwrap(
        await api.POST("/api/v1/tasks/{task_id}/defer", {
          params: { path: { task_id: input.taskId } },
          body: { until: input.until, move_deadline: false, replan_now: true },
        }),
        "POST /tasks/{id}/defer",
      ),

    onSuccess: (data, input) => {
      refresh([qk.tasksAll(), qk.task(input.taskId)]);
      if (data.undo) announce(data.undo);
    },
  });
}
