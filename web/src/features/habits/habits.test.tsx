import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it } from "vitest";
import { server } from "@/test/msw/server";
import { HabitsScreen, streakDays, type Habit } from "./index";

const habit = {
  id: "h1",
  name: "Gym",
  weekdays: [1, 2, 3, 4, 5, 6],
  ideal_min: 180,
  min_min: 60,
  not_before: "06:00:00",
  not_after: "09:30:00",
  ideal_time: "06:00:00",
  priority_key: "medium",
  compressible: true,
  calendar_id: "cal-1",
  state: "active",
  streak_current: 12,
  streak_best: 20,
  consecutive_skips: 2,
  skip_warning: true,
  compressions_this_week: 1,
  is_hard: false,
  today: {
    habit_id: "h1",
    name: "Gym",
    date: "2026-12-14",
    state: "scheduled",
    occurrence_state: "scheduled",
    planned_min: 180,
    actual_min: 0,
    streak: 12,
    warning: "one more ends the streak",
  },
  active_from: "2026-11-01",
  ended_at: null,
  archived_at: null,
  created_by: "user",
  created_auto_approved: false,
  updated_by: "user",
  updated_auto_approved: false,
  is_ai: false,
  is_auto: false,
  created_at: "2026-11-01T09:00:00+05:30",
  updated_at: "2026-12-13T09:00:00+05:30",
};

let logBodies: unknown[] = [];

function wrap(children: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

beforeEach(() => {
  logBodies = [];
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
        habit_defaults: { min_min: 60 },
        vocabulary: [],
      }),
    ),
    http.get("/api/v1/habits", () =>
      HttpResponse.json({
        active: [habit],
        ended: [],
        archived: [],
        counts: { active: 1, ended: 0, archived: 0 },
      }),
    ),
    http.get("/api/v1/calendars", () => HttpResponse.json([])),
    http.post("/api/v1/habits/:id/log", async ({ request }) => {
      logBodies.push(await request.clone().json());
      return HttpResponse.json({
        habit,
        undo: { token: "t", label: "Logged Gym", expires_at: "2099-01-01T00:00:00Z" },
      });
    }),
    http.delete("/api/v1/habits/:id", () => HttpResponse.json(habit)),
  );
});

describe("streakDays", () => {
  it("marks today from the occurrence state and full dots inside the streak", () => {
    const days = streakDays(
      habit as unknown as Habit,
      "Asia/Kolkata",
      new Date("2026-12-14T09:00:00+05:30"),
    );
    expect(days).toHaveLength(7);
    expect(days[6]?.date).toBe("2026-12-14");
    expect(days[6]?.state).toBe("gap");
    expect(days[5]?.state).toBe("full");
  });
});

describe("HabitsScreen", () => {
  it("renders the card with weekday letters, warning status and compression chip", async () => {
    render(wrap(<HabitsScreen />));
    expect(await screen.findByText("Gym")).toBeInTheDocument();
    expect(screen.getByText(/one more ends the streak/)).toBeInTheDocument();
    expect(screen.getByText(/3h → min 1h/)).toBeInTheDocument();
    expect(screen.getByText(/Under pressure — what happens/)).toBeInTheDocument();
  });

  it("ticks today's habit", async () => {
    render(wrap(<HabitsScreen />));
    fireEvent.click(await screen.findByRole("button", { name: "Tick" }));
    await waitFor(() => expect(logBodies).toEqual([{ date: null, minutes: null, done: true }]));
  });
});
