import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it } from "vitest";
import { server } from "@/test/msw/server";
import { SettingsScreen } from "./index";

const settingsBody = {
  general: { timezone: "Asia/Kolkata", week_starts_on: 1, theme: "system", onboarded_steps: {} },
  block_rules: {
    min_chunk_min: 15,
    max_chunk_min: 120,
    slot_granularity_min: 15,
    planning_window_days: 14,
    buffers_by_effort: { deep: 10 },
    auto_apply_safe: false,
    auto_apply_creates: "when_safe",
    safe_create_lead_min: 60,
    ask_before_cross_day_moves: true,
    streak_break_threshold: 3,
    shrink_mode: "minimal",
    placement_order: "earliest_first",
    replan_debounce_sec: 30,
  },
  working_hours: {
    days: {
      "1": {
        office: { start: "09:00:00", end: "17:00:00" },
        earliest_block: "06:00:00",
        latest_block_end: "22:00:00",
      },
      "2": { office: null, earliest_block: "06:00:00", latest_block_end: "22:00:00" },
      "3": { office: null, earliest_block: "06:00:00", latest_block_end: "22:00:00" },
      "4": { office: null, earliest_block: "06:00:00", latest_block_end: "22:00:00" },
      "5": { office: null, earliest_block: "06:00:00", latest_block_end: "22:00:00" },
      "6": { office: null, earliest_block: "06:00:00", latest_block_end: "22:00:00" },
      "7": { office: null, earliest_block: "06:00:00", latest_block_end: "22:00:00" },
    },
  },
  habit_defaults: {
    min_min: 20,
    compressible: true,
    not_before: "06:00:00",
    not_after: "22:00:00",
    priority_key: "medium",
  },
  task_defaults: {
    subject_key: null,
    priority_key: null,
    effort_key: "medium",
    split_key: "single",
    inference: {
      priority_words: { high: ["urgent"] },
      deadline_phrases: ["tomorrow"],
      deadline_time: "18:00:00",
      estimate_from_last_similar: false,
    },
  },
  vocabulary: [
    { kind: "priority", key: "high", label: "High" },
    { kind: "effort", key: "medium", label: "Medium" },
    { kind: "split_mode", key: "single", label: "Single" },
    { kind: "subject", key: "cybersec", label: "Cybersec", meta: { keywords: ["idor"] } },
  ],
  meta: {
    general: { version: 2 },
    block_rules: { version: 5 },
    working_hours: { version: 1 },
    habit_defaults: { version: 1 },
    task_defaults: { version: 1 },
  },
};

function wrap(children: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

let patchCalls: { section: string; body: unknown }[] = [];

beforeEach(() => {
  patchCalls = [];
  server.use(
    http.get("/api/v1/settings", () => HttpResponse.json(settingsBody)),
    http.patch("/api/v1/settings/:section", async ({ params, request }) => {
      patchCalls.push({ section: String(params.section), body: await request.clone().json() });
      return HttpResponse.json({
        section: params.section,
        data: {},
        version: 99,
        updated_at: "2026-12-14T00:00:00Z",
        updated_by: "me",
      });
    }),
    http.post("/api/v1/settings/:section/reset", () => HttpResponse.json({})),
  );
});

describe("SettingsScreen", () => {
  it("saves a general field on blur with the section version, and the header confirms", async () => {
    render(wrap(<SettingsScreen />));
    const tz = await screen.findByLabelText("Timezone");
    fireEvent.change(tz, { target: { value: "Europe/London" } });
    fireEvent.blur(tz);

    await waitFor(() => expect(patchCalls).toHaveLength(1));
    expect(patchCalls[0]?.section).toBe("general");
    expect(patchCalls[0]?.body).toMatchObject({
      data: { timezone: "Europe/London", week_starts_on: 1 },
      version: 2,
    });
    expect(await screen.findByText(/All changes saved live/)).toBeInTheDocument();
  });

  it("block rules switch saves the merged section", async () => {
    render(wrap(<SettingsScreen />));
    fireEvent.click(await screen.findByRole("button", { name: "Block rules" }));
    fireEvent.click(await screen.findByRole("switch", { name: /Auto-apply safe moves/ }));

    await waitFor(() => expect(patchCalls).toHaveLength(1));
    expect(patchCalls[0]).toMatchObject({
      section: "block_rules",
      body: { data: { auto_apply_safe: true, min_chunk_min: 15 }, version: 5 },
    });
  });

  it("working hours day toggle clears office", async () => {
    render(wrap(<SettingsScreen />));
    fireEvent.click(await screen.findByRole("button", { name: "Working hours" }));
    fireEvent.click(await screen.findByLabelText("Mon has office hours"));

    await waitFor(() => expect(patchCalls).toHaveLength(1));
    const body = patchCalls[0]?.body as { data: { days: Record<string, { office: unknown }> } };
    expect(body.data.days["1"]?.office).toBeNull();
  });
});
