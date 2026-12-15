"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "../client";
import { qk } from "../keys";
import { unwrap } from "../result";
import type { components } from "../schema";

/**
 * Onboarding hooks (WEB-27): server-stored step progress
 * (`settings.general.onboarded_steps`) and the read-only recurring-series
 * habit suggestions. Marking a step goes through the audited settings
 * writer server-side; suggestions create nothing until accepted.
 */
export type OnboardingStep = components["schemas"]["OnboardingStepIn"]["step"];
export type HabitSuggestion = components["schemas"]["HabitSuggestionOut"];

export const ONBOARDING_STEPS: OnboardingStep[] = [
  "google",
  "location",
  "office_hours",
  "calendars_habits",
];

export function useOnboardingState() {
  return useQuery({
    queryKey: [...qk.all, "onboarding"] as const,
    queryFn: async () => unwrap(await api.GET("/api/v1/onboarding/state"), "GET /onboarding/state"),
  });
}

export function useMarkOnboardingStep() {
  return useMutation({
    mutationFn: async (input: { step: OnboardingStep; done?: boolean }) =>
      unwrap(
        await api.POST("/api/v1/onboarding/step", {
          body: { step: input.step, done: input.done ?? true },
        }),
        "POST /onboarding/step",
      ),
  });
}

export function useHabitSuggestions(enabled: boolean) {
  return useQuery({
    queryKey: [...qk.all, "onboarding", "suggestions"] as const,
    enabled,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/onboarding/habit-suggestions"),
        "GET /onboarding/habit-suggestions",
      ),
  });
}
