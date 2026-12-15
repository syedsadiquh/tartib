import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { server } from "@/test/msw/server";
import { WeekScreen, WeekAgenda, overlapsProtected, snapToGrid } from "./index";

const block = {
  id: "b1",
  kind: "task_chunk",
  title: "W2D5 Vulnerability scanning",
  start: "2026-12-14T09:41:00+05:30",
  end: "2026-12-14T12:00:00+05:30",
  minutes: 139,
  ref_type: "task",
  ref_id: "t1",
  calendar_color: "#039be5",
  effort_key: null,
  priority_key: "high",
  state: "scheduled",
  pinned: false,
  compressed_from: null,
  chunk_index: 1,
  chunk_count: 1,
  overflow: false,
  why: ["High priority"],
  is_ai: false,
  is_auto: false,
  subtitle: "",
  rule: null,
};

function day(date: string, blocks: unknown[] = [], overload: Record<string, number> | null = null) {
  return { date, label: date, planned_min: 180, done_min: 45, deadlines: 1, overload, blocks };
}

const week = {
  total_planned_min: 600,
  proposals: [],
  days: [
    day("2026-12-14", [block], { short_min: 30 }),
    day("2026-12-15"),
    day("2026-12-16"),
    day("2026-12-17"),
    day("2026-12-18"),
    day("2026-12-19"),
    day("2026-12-20"),
  ],
};

let weekUrls: string[] = [];

function wrap(children: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

beforeEach(() => {
  weekUrls = [];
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
        working_hours: {
          days: Object.fromEntries(
            [1, 2, 3, 4, 5, 6, 7].map((d) => [
              String(d),
              {
                office: { start: "09:00", end: "17:00" },
                earliest_block: "05:00",
                latest_block_end: "22:00",
              },
            ]),
          ),
        },
      }),
    ),
    http.get("/api/v1/week", ({ request }) => {
      weekUrls.push(request.url);
      return HttpResponse.json(week);
    }),
    http.get("/api/v1/tasks", () =>
      HttpResponse.json({
        items: [{ id: "tray-1", title: "Unscheduled essay", remaining_min: 90 }],
        counts: {
          all: 1,
          inbox: 1,
          scheduled: 0,
          overdue: 0,
          backlog: 0,
          done: 0,
          by_agent: 0,
          auto_approved: 0,
        },
        next_cursor: null,
      }),
    ),
  );
});

describe("WeekScreen", () => {
  it("renders day headers with done/deadline/overload and the unscheduled tray", async () => {
    render(wrap(<WeekScreen />));

    expect(await screen.findAllByText("W2D5 Vulnerability scanning")).not.toHaveLength(0);
    expect(screen.getAllByText(/FLAGGED: 30m/).length).toBeGreaterThan(0);
    expect(screen.getByText(/Unscheduled essay/)).toBeInTheDocument();
    expect(screen.getByText(/1h30 left/)).toBeInTheDocument();
  });

  it("next week refetches with the shifted from date", async () => {
    render(wrap(<WeekScreen />));
    fireEvent.click(await screen.findByLabelText("Next week"));

    await waitFor(() => expect(weekUrls.some((u) => u.includes("from=2026-12-21"))).toBe(true));
  });

  it("Pin here moves the placement through the move endpoint", async () => {
    const bodies: unknown[] = [];
    server.use(
      http.post("/api/v1/placements/:id/move", async ({ request }) => {
        bodies.push(await request.clone().json());
        return HttpResponse.json({
          undo: { token: "t", label: "Pinned", expires_at: "2099-01-01T00:00:00Z" },
        });
      }),
    );
    render(wrap(<WeekScreen />));
    fireEvent.click(await screen.findByLabelText("Actions for W2D5 Vulnerability scanning"));
    fireEvent.click(await screen.findByRole("button", { name: "Pin here" }));

    await waitFor(() =>
      expect(bodies).toEqual([
        { start: "2026-12-14T09:41:00+05:30", end: "2026-12-14T12:00:00+05:30" },
      ]),
    );
  });
});

describe("drag helpers", () => {
  it("snaps drop minutes to the slot grid", () => {
    expect(snapToGrid(581, 15)).toBe(585);
    expect(snapToGrid(582, 15)).toBe(585);
    expect(snapToGrid(587, 15)).toBe(585);
  });

  it("refuses a drop overlapping a prayer but allows overlapping a meeting", () => {
    const prayer = { ...block, id: "bp", kind: "prayer", title: "Dhuhr" };
    const meeting = { ...block, id: "bm", kind: "meeting", title: "Standup" };
    const start = new Date("2026-12-14T12:20:00+05:30").getTime();
    const end = start + 30 * 60_000;
    // block fixture runs 09:41-12:00; prayer window below overlaps the probe slot.
    const prayerBlock = {
      ...prayer,
      start: "2026-12-14T12:20:00+05:30",
      end: "2026-12-14T12:50:00+05:30",
    };
    const meetingBlock = {
      ...meeting,
      start: "2026-12-14T12:20:00+05:30",
      end: "2026-12-14T12:50:00+05:30",
    };
    expect(overlapsProtected([prayerBlock] as never[], start, end)).toBe(true);
    expect(overlapsProtected([meetingBlock] as never[], start, end)).toBe(false);
    expect(overlapsProtected([prayerBlock] as never[], start, end, "bp")).toBe(false);
  });
});

describe("WeekAgenda (mobile)", () => {
  it("groups by day with TODAY and overload headers, swipe-left fires onSwipe, sticky overload links to decisions", () => {
    const onSwipe = vi.fn();
    const habitBlock = { ...block, id: "bh", kind: "habit", title: "Gym", compressed_from: 180 };
    render(
      <WeekAgenda
        days={[
          {
            date: "2026-12-14",
            done_min: 45,
            overload: { short_min: 30 },
            blocks: [block as never, habitBlock as never],
          },
          { date: "2026-12-15", done_min: 0, overload: null, blocks: [] },
        ]}
        today="2026-12-14"
        timeZone="Asia/Kolkata"
        onOpen={() => {}}
        onSwipe={onSwipe}
      />,
    );

    expect(screen.getByText(/MON 14 · TODAY/)).toBeInTheDocument();
    expect(screen.getByText(/FLAGGED: 30m SHORT/)).toBeInTheDocument();
    expect(screen.getByText(/would shrink — compressed from 3h/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /OVERLOAD/ })).toHaveAttribute("href", "/decisions");

    const row = screen.getByTestId("agenda-b1");
    fireEvent.touchStart(row, { touches: [{ clientX: 200 }] });
    fireEvent.touchEnd(row, { changedTouches: [{ clientX: 100 }] });
    expect(onSwipe).toHaveBeenCalledWith(expect.objectContaining({ id: "b1" }));
  });
});
