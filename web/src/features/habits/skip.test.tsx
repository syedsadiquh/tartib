import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it } from "vitest";
import { server } from "@/test/msw/server";
import { ReactivateSheet, SkipUntilSheet } from "./skipFlows";
import { addDays, todayKey } from "@/lib/time";
import type { Habit } from "./index";

const habit = {
  id: "h1",
  name: "Gym",
  weekdays: [1, 2, 3, 4, 5, 6],
  ideal_min: 180,
  min_min: 60,
  not_before: "06:00:00",
  not_after: "09:30:00",
  ideal_time: "19:00:00",
  priority_key: "medium",
  compressible: true,
  calendar_id: null,
  state: "ended",
  streak_current: 0,
  streak_best: 14,
  consecutive_skips: 3,
  skip_warning: false,
  compressions_this_week: 2,
  is_hard: false,
  today: {
    habit_id: "h1",
    name: "Gym",
    date: "2026-12-14",
    state: "scheduled",
    occurrence_state: null,
    planned_min: 180,
    actual_min: 0,
    streak: 0,
    warning: null,
  },
  active_from: "2026-11-01",
  ended_at: "2026-12-10",
  archived_at: null,
  created_by: "user",
  created_auto_approved: false,
  updated_by: "user",
  updated_auto_approved: false,
  is_ai: false,
  is_auto: false,
  created_at: "2026-11-01T09:00:00+05:30",
  updated_at: "2026-12-13T09:00:00+05:30",
} as unknown as Habit;

let previewUrls: string[] = [];
let skipBodies: unknown[] = [];
let reactivateBodies: unknown[] = [];

function wrap(children: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

beforeEach(() => {
  previewUrls = [];
  skipBodies = [];
  reactivateBodies = [];
  window.matchMedia = ((query: string) =>
    ({
      matches: false,
      media: query,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
      dispatchEvent: () => false,
    }) as unknown as MediaQueryList) as typeof window.matchMedia;
  server.use(
    http.get("/api/v1/settings", () =>
      HttpResponse.json({
        meta: [],
        json_schema: {},
        general: { timezone: "Asia/Kolkata", week_starts_on: 1 },
      }),
    ),
    http.get("/api/v1/habits/:id/skip-preview", ({ request }) => {
      previewUrls.push(request.url);
      const until = new URL(request.url).searchParams.get("until") ?? "2026-12-15";
      return HttpResponse.json({
        until,
        occurrences_in_span: 3,
        will_end_streak: true,
        ends_on: "2026-12-16",
        streak_now: 14,
        frees: [{ start: "2026-12-15T18:30:00+05:30", end: "2026-12-15T21:30:00+05:30" }],
        message: "3 occurrences fall in this span — this will end your 14-day streak on Wed 16.",
      });
    }),
    http.post("/api/v1/habits/:id/skip", async ({ request }) => {
      skipBodies.push(await request.clone().json());
      return HttpResponse.json({
        skipped_dates: ["2026-12-15"],
        frees: [],
        message: "Skipped Gym",
        undo: { token: "t", label: "Skipped Gym", expires_at: "2099-01-01T00:00:00Z" },
      });
    }),
    http.post("/api/v1/habits/:id/reactivate", async ({ request }) => {
      reactivateBodies.push(await request.clone().json());
      return HttpResponse.json(habit);
    }),
  );
});

describe("SkipUntilSheet", () => {
  it("shows the server consequence before confirming, then posts the until span", async () => {
    // The fixture dates are illustrative; "tomorrow" is whatever the
    // settings timezone says today is — hard-coding it rots daily.
    const tomorrow = addDays(todayKey("Asia/Kolkata"), 1);
    render(wrap(<SkipUntilSheet habit={habit} open onClose={() => {}} />));

    expect(await screen.findByText(/this will end your 14-day streak/)).toBeInTheDocument();
    expect(screen.getByText(/18:30.*21:30 freed/)).toBeInTheDocument();
    expect(previewUrls.some((u) => u.includes(`until=${tomorrow}`))).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: "Skip and end streak" }));

    await waitFor(() => expect(skipBodies).toEqual([{ scope: "until", until: tomorrow }]));
  });
});

describe("ReactivateSheet", () => {
  it("reactivates from tomorrow when that option is picked", async () => {
    render(wrap(<ReactivateSheet habit={habit} open onClose={() => {}} />));

    fireEvent.click(await screen.findByLabelText(/Reactivate from tomorrow/));
    fireEvent.click(screen.getByRole("button", { name: "Reactivate" }));

    await waitFor(() => expect(reactivateBodies).toEqual([{ start: "tomorrow" }]));
  });
});
