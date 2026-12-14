"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "../client";
import { qk } from "../keys";
import { unwrap } from "../result";

/** Discovered calendars, for the capture form's calendar select and inference. */
export function useCalendars() {
  return useQuery({
    queryKey: [...qk.all, "calendars"] as const,
    queryFn: async () => unwrap(await api.GET("/api/v1/calendars"), "GET /calendars"),
  });
}

/**
 * The explicit AI second opinion (CAP-8): the only network parse the capture
 * sheet ever makes, and only on the button tap — typing stays local.
 */
export function useCaptureParse() {
  return useMutation({
    mutationFn: async (input: { text: string; useLlm: boolean }) =>
      unwrap(
        await api.POST("/api/v1/capture/parse", {
          body: { text: input.text, use_llm: input.useLlm },
        }),
        "POST /capture/parse",
      ),
  });
}
