import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it } from "vitest";
import { server } from "@/test/msw/server";
import { TodayScreen } from "./index";

const TZ = "Asia/Kolkata";
const habitId = "00000000-0000-0000-0000-0000000000aa";
const taskId = "00000000-0000-0000-0000-0000000000bb";
const placementId = "00000000-0000-0000-0000-0000000000cc";

const block = {
  id: placementId,
  kind: "task_chunk",
  title: "W2D5 Vulnerability scanning",
  start: "2026-12-14T09:41:00+05:30",
  end: "2026-12-14T12:00:00+05:30",
  minutes: 139,
  ref_type: "task",
  ref_id: taskId,
  calendar_color: "#039be5",
  effort_key: null,
  priority_key: "high",
  state: "scheduled",
  pinned: false,
  compressed_from: null,
  chunk_index: 1,
  chunk_count: 1,
  overflow: false,
  why: ["High priority, due Friday"],
  is_ai: false,
  is_auto: false,
  subtitle: "",
  rule: null,
};

const today = {
  date: "2026-12-14",
  now: "2026-12-14T09:50:00+05:30",
  stats: { planned_min: 250, done_min: 90, left_min: 160, slack_min: 55 },
  current_block: block,
  next_prayer: {
    name: "Dhuhr",
    start: "2026-12-14T12:20:00+05:30",
    countdown_min: 150,
    progress_pct: 40,
  },
  timeline: [block],
  habits_today: [
    {
      habit_id: habitId,
      name: "Gym",
      state: "scheduled",
      planned_min: 180,
      actual_min: 0,
      streak: 12,
      warning: "one more ends the streak",
    },
  ],
  engine_notices: [
    {
      rule: "habit.min_shrink",
      title: "Compressed Gym",
      detail: "Compressed, not displaced.",
      ts: "2026-12-14T06:00:00+05:30",
    },
  ],
  up_next: [],
  plan: { proposed_run_id: null, ask_count: 0, safe_count: 0 },
  flags_count: 1,
  proposals: [],
};

function wrap(children: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

let habitLogBodies: unknown[] = [];
let progressBodies: unknown[] = [];

beforeEach(() => {
  habitLogBodies = [];
  progressBodies = [];
  // jsdom has no matchMedia; the shell's breakpoint hook needs one to mount.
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
        general: { timezone: TZ, week_starts_on: 1 },
      }),
    ),
    http.get("/api/v1/today", () => HttpResponse.json(today)),
    http.post("/api/v1/habits/:id/log", async ({ request }) => {
      habitLogBodies.push(await request.clone().json());
      return HttpResponse.json({
        habit: { id: habitId, name: "Gym" },
        undo: { token: "tok-habit", label: "Logged Gym", expires_at: "2099-01-01T00:00:00Z" },
      });
    }),
    http.post("/api/v1/placements/:id/progress", async ({ request }) => {
      progressBodies.push(await request.clone().json());
      return HttpResponse.json({
        task: { id: taskId },
        undo: { token: "tok-progress", label: "Logged 15m", expires_at: "2099-01-01T00:00:00Z" },
      });
    }),
  );
});

describe("TodayScreen", () => {
  it("renders stats, the current block, habits and the flags card from the fixture", async () => {
    render(wrap(<TodayScreen />));

    expect((await screen.findAllByText("W2D5 Vulnerability scanning")).length).toBeGreaterThan(0);
    expect(screen.getByText("Planned")).toBeInTheDocument();
    expect(screen.getByText("Gym")).toBeInTheDocument();
    expect(screen.getByText(/one more ends the streak/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Review flagged/ })).toHaveAttribute(
      "href",
      "/decisions",
    );
    expect(screen.getByText(/Compressed Gym/)).toBeInTheDocument();
  });

  it("ticks a habit with one tap", async () => {
    render(wrap(<TodayScreen />));
    fireEvent.click(await screen.findByRole("button", { name: /Tick Gym/ }));

    await waitFor(() =>
      expect(habitLogBodies).toEqual([{ date: null, minutes: null, done: true }]),
    );
  });

  it("+15m posts placement progress", async () => {
    render(wrap(<TodayScreen />));
    fireEvent.click(await screen.findAllByRole("button", { name: "+15m" }).then((b) => b[0]!));

    await waitFor(() => expect(progressBodies).toEqual([{ minutes: 15 }]));
  });
});
