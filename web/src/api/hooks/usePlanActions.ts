"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "../client";
import { qk } from "../keys";
import { unwrap } from "../result";
import { useRefreshSchedule } from "./useUndo";
import type { components } from "../schema";

/**
 * The plan review loop (WEB-20): read the proposed run, accept a subset
 * (with drag overrides) through the hard-confirm apply, or reject changes
 * one by one ("not now", suppressed server-side for 24 h). Every mutation
 * refreshes the schedule queries so ghosts redraw from the new proposal.
 */
export type PlanRun = components["schemas"]["PlanRunOut"];
export type PlanChange = components["schemas"]["ChangeOut"];

export function useCurrentPlan() {
  return useQuery({
    queryKey: [...qk.plan(), "current"] as const,
    queryFn: async () => unwrap(await api.GET("/api/v1/plan/current"), "GET /plan/current"),
  });
}

export function useApplyPlan() {
  const refresh = useRefreshSchedule();
  return useMutation({
    mutationFn: async (input: {
      planRunId: string;
      accept: string[];
      overrides?: Record<string, { start: string; end: string }>;
    }) =>
      unwrap(
        await api.POST("/api/v1/plan/apply", {
          body: {
            plan_run_id: input.planRunId,
            accept: input.accept,
            overrides:
              input.overrides && Object.keys(input.overrides).length > 0
                ? input.overrides
                : undefined,
            confirm: true,
          },
        }),
        "POST /plan/apply",
      ),
    onSuccess: () => refresh([qk.plan(), qk.today(), qk.weekAll()]),
  });
}

export function useRejectPlan() {
  const refresh = useRefreshSchedule();
  return useMutation({
    mutationFn: async (input: { planRunId: string; changeIds?: string[] }) =>
      unwrap(
        await api.POST("/api/v1/plan/reject", {
          body: { plan_run_id: input.planRunId, change_ids: input.changeIds },
        }),
        "POST /plan/reject",
      ),
    onSuccess: () => refresh([qk.plan(), qk.today(), qk.weekAll()]),
  });
}

/** The original run-plan hook (WEB-03 §3.2), kept for the shell badge. */
export function useRunPlan(options?: { dropHints?: boolean }) {
  const refresh = useRefreshSchedule();
  return useMutation({
    mutationFn: async () =>
      unwrap(
        await api.POST("/api/v1/plan/run", { body: { drop_hints: options?.dropHints ?? false } }),
        "POST /plan/run",
      ),
    onSuccess: () => refresh([qk.plan(), qk.today()]),
  });
}
