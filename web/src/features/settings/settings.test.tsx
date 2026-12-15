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
  precedence: {
    order: ["meetings", "prayers", "office_hours", "pinned", "habits", "tasks", "backlog"],
  },
  prayers: {
    location_name: "Rairangpur",
    latitude: 21.27,
    longitude: 86.1,
    method_id: 3,
    madhab: "shafi",
    jummah_overrides_dhuhr: true,
    qada_rule: "after_isha",
    qada_cap_per_day: 2,
    qada_gap_min: 10,
    meeting_gap_min: 5,
    drift_threshold_min: 10,
    prayers: [
      {
        name: "fajr",
        enabled: true,
        mode: "fixed",
        fixed_time: "05:30:00",
        computed_offset_min: 0,
        duration_min: 20,
        window_start_offset_min: -15,
        window_end_offset_min: 45,
        edge_min: 5,
        notify_lead_min: 10,
      },
      {
        name: "dhuhr",
        enabled: true,
        mode: "computed",
        fixed_time: null,
        computed_offset_min: 0,
        duration_min: 30,
        window_start_offset_min: -15,
        window_end_offset_min: 60,
        edge_min: 5,
        notify_lead_min: 10,
      },
    ],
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
    precedence: { version: 4 },
    prayers: { version: 7 },
  },
};

function wrap(children: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

let patchCalls: { section: string; body: unknown }[] = [];
let previewBodies: unknown[] = [];

beforeEach(() => {
  patchCalls = [];
  previewBodies = [];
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
    http.post("/api/v1/settings/precedence/preview", async ({ request }) => {
      previewBodies.push(await request.clone().json());
      return HttpResponse.json({
        warnings: [],
        changes_this_week: { create: 1, move: 2, resize: 0, delete: 0, safe: 1, ask: 2, flags: 0 },
        sample_changes: [],
      });
    }),
    http.get("/api/v1/prayers", () =>
      HttpResponse.json({
        date: "2026-12-14",
        prayers: [
          {
            id: "p-dhuhr",
            name: "dhuhr",
            label: "Dhuhr",
            anchor: "2026-12-14T12:20:00+05:30",
            window: { start: "2026-12-14T12:20:00+05:30", end: "2026-12-14T13:20:00+05:30" },
            block: null,
            state: "normal",
            qada_index: null,
            drift: {
              source: null,
              reference_at: null,
              drift_min: null,
              drift_flag: false,
              flags: [],
            },
            next: true,
            countdown_min: 150,
            rule: "prayer.placed",
          },
        ],
        flags: [],
      }),
    ),
  );
});

describe("SettingsScreen", () => {
  it("saves a general field on blur with the section version, and the header confirms", async () => {
    render(wrap(<SettingsScreen />));
    fireEvent.click(await screen.findByRole("button", { name: "General" }));
    const tz = await screen.findByLabelText("Timezone");
    fireEvent.change(tz, { target: { value: "Europe/London" } });
    fireEvent.blur(tz);

    await waitFor(() => expect(patchCalls).toHaveLength(1));
    expect(patchCalls[0]?.section).toBe("general");
    expect(patchCalls[0]?.body).toMatchObject({
      data: { timezone: "Europe/London", week_starts_on: 1 },
      version: 2,
    });
    expect(await screen.findByText(/All changes saved/)).toBeInTheDocument();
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

describe("SettingsScreen slice B", () => {
  it("precedence: save stays disabled until this order is previewed, then saves", async () => {
    render(wrap(<SettingsScreen />));
    fireEvent.click(await screen.findByRole("button", { name: "Precedence" }));

    expect(screen.getByRole("button", { name: "Save order" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Move Habits up" }));
    fireEvent.click(screen.getByRole("button", { name: "Move Habits up" }));
    fireEvent.click(screen.getByRole("button", { name: "Move Habits up" }));
    expect(await screen.findByText(/Moving Prayers below Habits/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Preview effect on this week" }));
    await waitFor(() => expect(previewBodies).toHaveLength(1));
    expect(previewBodies[0]).toEqual({
      order: ["meetings", "habits", "prayers", "office_hours", "pinned", "tasks", "backlog"],
    });
    expect(await screen.findByText(/3 changes this week/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Save order" }));
    await waitFor(() => expect(patchCalls).toHaveLength(1));
    expect(patchCalls[0]).toMatchObject({
      section: "precedence",
      body: {
        data: {
          order: ["meetings", "habits", "prayers", "office_hours", "pinned", "tasks", "backlog"],
        },
        version: 4,
      },
    });
  });

  it("prayers: today table renders mode + anchor; duration save patches the section", async () => {
    render(wrap(<SettingsScreen />));
    fireEvent.click(await screen.findByRole("button", { name: "Prayers" }));

    expect(await screen.findByText(/Computed vs fixed/)).toBeInTheDocument();
    expect(await screen.findByText("Dhuhr")).toBeInTheDocument();
    expect(screen.getByText("computed")).toBeInTheDocument();

    const duration = screen.getAllByLabelText("Duration (min)")[1]!;
    fireEvent.change(duration, { target: { value: "45" } });
    fireEvent.blur(duration);
    await waitFor(() => expect(patchCalls).toHaveLength(1));
    const body = patchCalls[0]?.body as {
      data: { prayers: { name: string; duration_min: number }[] };
      version: number;
    };
    expect(body.version).toBe(7);
    expect(body.data.prayers[1]).toMatchObject({ name: "dhuhr", duration_min: 45 });
  });
});
