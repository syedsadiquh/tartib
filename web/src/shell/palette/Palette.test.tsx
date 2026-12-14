import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { server } from "@/test/msw/server";
import { Palette } from "./Palette";

/**
 * The palette end to end (WEB-06): type "skip gym", press Enter, and the skip
 * that ran is the one the highlighted row promised — plus the undo toast the
 * mutation raises.
 */

const push = vi.fn();
vi.mock("next/navigation", () => ({
  usePathname: () => "/today",
  useRouter: () => ({
    push,
    replace: push,
    prefetch: vi.fn(),
    back: vi.fn(),
    forward: vi.fn(),
    refresh: vi.fn(),
  }),
}));

const toast = vi.fn();
vi.mock("sonner", () => ({
  toast: Object.assign((...args: unknown[]) => toast(...args), {
    success: vi.fn(),
    error: vi.fn(),
  }),
}));

function wrap(children: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

const habit = {
  id: "h_gym",
  name: "Gym",
  weekdays: [1, 3, 5],
  ideal_min: 45,
  min_min: 20,
  not_before: "06:00:00",
  not_after: "22:00:00",
  ideal_time: null,
  priority_key: "habits",
  compressible: true,
  calendar_id: null,
  state: "active",
  streak_current: 4,
  streak_best: 9,
  consecutive_skips: 0,
  skip_warning: false,
  compressions_this_week: 0,
  is_hard: false,
  today: { date: "2026-12-14", occurrence_state: "scheduled", actual_min: 0, compressed_min: 0 },
  active_from: "2026-01-01",
  ended_at: null,
  archived_at: null,
  created_by: "owner",
  created_auto_approved: false,
  updated_by: "owner",
  updated_auto_approved: false,
  is_ai: false,
  is_auto: false,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

beforeEach(() => {
  push.mockClear();
  server.use(
    http.get("/api/v1/settings", () =>
      HttpResponse.json({
        general: { timezone: "Asia/Kolkata", week_starts_on: 1, theme: "system" },
        precedence: {
          order: ["meetings", "prayers", "office_hours", "pinned", "habits", "tasks", "backlog"],
        },
        meta: [],
        json_schema: {},
      }),
    ),
    http.get("/api/v1/habits", () =>
      HttpResponse.json({ active: [habit], ended: [], archived: [], counts: {} }),
    ),
    http.get("/api/v1/tasks", () =>
      HttpResponse.json({ items: [], counts: {}, next_cursor: null }),
    ),
    http.get("/api/v1/prayers", () =>
      HttpResponse.json({ date: "2026-12-14", prayers: [], flags: [] }),
    ),
  );
});

describe("Palette", () => {
  it("lists the three skip variants for “skip gym”", async () => {
    render(wrap(<Palette open onOpenChange={() => {}} />));

    const input = screen.getByPlaceholderText("Search or type a task…");
    fireEvent.change(input, { target: { value: "skip gym" } });

    expect(await screen.findByText("Skip Gym today")).toBeInTheDocument();
    expect(screen.getByText("Skip Gym until tomorrow")).toBeInTheDocument();
    expect(screen.getByText("Skip Gym until end of week")).toBeInTheDocument();
    // The other habits' rows are filtered out.
    expect(screen.queryByText(/Quran/)).not.toBeInTheDocument();
  });

  it("runs the highlighted skip on Enter and raises the undo toast", async () => {
    let body: unknown = null;
    server.use(
      http.post("/api/v1/habits/:habitId/skip", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({
          skipped: ["2026-12-14"],
          undo: {
            token: "tok_1",
            label: "Skipped Gym today",
            expires_at: new Date(Date.now() + 15_000).toISOString(),
          },
        });
      }),
    );

    const onOpenChange = vi.fn();
    render(wrap(<Palette open onOpenChange={onOpenChange} />));

    const input = screen.getByPlaceholderText("Search or type a task…");
    fireEvent.change(input, { target: { value: "skip gym" } });
    await screen.findByText("Skip Gym today");

    fireEvent.keyDown(input, { key: "Enter" });

    await waitFor(() => expect(body).toEqual({ scope: "today", until: null }));
    await waitFor(() => expect(toast).toHaveBeenCalledWith("Skipped Gym today", expect.anything()));
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it("offers a task-shaped query as a new task, first", async () => {
    render(wrap(<Palette open onOpenChange={() => {}} />));

    fireEvent.change(screen.getByPlaceholderText("Search or type a task…"), {
      target: { value: "2h DBMS revision before fri" },
    });

    const add = await screen.findByText("Add task “2h DBMS revision before fri”");
    fireEvent.click(add);

    expect(push).toHaveBeenCalledWith("/today?capture=1&text=2h%20DBMS%20revision%20before%20fri");
  });

  it("says so when nothing matches", async () => {
    render(wrap(<Palette open onOpenChange={() => {}} />));

    fireEvent.change(screen.getByPlaceholderText("Search or type a task…"), {
      target: { value: "zzzz" },
    });

    expect(await screen.findByText(/No results/)).toBeInTheDocument();
  });
});
