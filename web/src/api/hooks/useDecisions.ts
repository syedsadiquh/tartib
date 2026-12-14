"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "../client";
import { qk } from "../keys";
import { unwrap } from "../result";
import { useAnnounceUndo, useRefreshSchedule } from "./useUndo";
import type { components } from "../schema";

/**
 * Decisions hooks (WEB-21): the grouped "needs you" list, per-task lever
 * previews/applies, and the held agent proposals. A lever apply lands with
 * an undo token and a re-plan, so success refreshes the schedule queries
 * and announces the server's undo label.
 */
export type Decisions = components["schemas"]["DecisionsOut"];
export type DecisionFlag = components["schemas"]["DecisionFlagOut"];
export type LeverCandidate = components["schemas"]["LeverCandidateOut"];

export function useDecisions() {
  return useQuery({
    queryKey: [...qk.all, "decisions"] as const,
    queryFn: async () => unwrap(await api.GET("/api/v1/decisions"), "GET /decisions"),
  });
}

export function useTaskLevers(taskId: string | undefined, enabled: boolean) {
  return useQuery({
    queryKey: [...qk.all, "decisions", "levers", taskId] as const,
    enabled: enabled && !!taskId,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/decisions/{task_id}/levers", {
          params: { path: { task_id: taskId as string } },
        }),
        "GET /decisions/{id}/levers",
      ),
  });
}

export function useApplyLever() {
  const refresh = useRefreshSchedule();
  const announce = useAnnounceUndo();
  return useMutation({
    mutationFn: async (input: {
      taskId: string;
      lever: LeverCandidate["lever"];
      params?: Record<string, unknown>;
    }) =>
      unwrap(
        await api.POST("/api/v1/decisions/{task_id}/lever", {
          params: { path: { task_id: input.taskId } },
          body: { lever: input.lever, params: input.params },
        }),
        "POST /decisions/{id}/lever",
      ),
    onSuccess: (data) => {
      refresh();
      if (data.undo) announce(data.undo);
    },
  });
}

export function useAgentProposals() {
  return useQuery({
    queryKey: [...qk.all, "agent", "proposals"] as const,
    queryFn: async () => unwrap(await api.GET("/api/v1/agent/proposals"), "GET /agent/proposals"),
  });
}

export function useDecideAgentProposal() {
  const refresh = useRefreshSchedule();
  return useMutation({
    mutationFn: async (input: { proposalId: string; decision: "approve" | "reject" }) =>
      unwrap(
        await api.POST(`/api/v1/agent/proposals/{proposal_id}/${input.decision}`, {
          params: { path: { proposal_id: input.proposalId } },
        }),
        `POST /agent/proposals/{id}/${input.decision}`,
      ),
    onSuccess: () => refresh(),
  });
}
