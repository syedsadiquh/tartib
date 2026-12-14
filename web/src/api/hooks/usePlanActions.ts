"use client";

import { useMutation } from "@tanstack/react-query";
import { api } from "../client";
import { qk } from "../keys";
import { unwrap } from "../result";
import { useRefreshSchedule } from "./useUndo";

/**
 * Running the planner from the shell's re-plan badge (WEB-03 §3.2).
 *
 * The engine queues the run and answers immediately with a `running` row; the
 * proposed result arrives later and the live-version hook (WEB-28) is what
 * notices. Nothing here waits on the engine, which is why there is no optimistic
 * update to make — the answer is "a run has started", not a schedule.
 */
export function useRunPlan() {
  const refresh = useRefreshSchedule();

  return useMutation({
    mutationFn: async () =>
      unwrap(await api.POST("/api/v1/plan/run", { body: { drop_hints: false } }), "POST /plan/run"),
    onSuccess: () => refresh([qk.plan(), qk.today()]),
  });
}
