import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it } from "vitest";
import { server } from "@/test/msw/server";
import { TasksScreen } from "./index";
import { groupTasks } from "./grouping";

const overdueId = "00000000-0000-0000-0000-0000000000a1";
const scheduledId = "00000000-0000-0000-0000-0000000000a2";

function task(overrides: Record<string, unknown> = {}) {
  return {
    id: scheduledId,
    title: "W2D4 IDOR practice",
    notes: "",
    est_min: 180,
    priority_key: "high",
    deadline: null,
    effort_key: "deep",
    split_key: "none",
    subject_key: "cybersec",
    calendar_id: "cal-1",
    calendar_inferred: false,
    min_chunk_min: null,
    state: "scheduled",
    logged_min: 0,
    remaining_min: 180,
    completed_at: null,
    deferred_until: null,
    flag: null,
    gates: [],
    subtasks: [],
    depends_on: [],
    placements: [],
    next_block: null,
    created_by: "user",
    created_auto_approved: false,
    updated_by: "user",
    updated_auto_approved: false,
    is_ai: false,
    is_auto: false,
    source: "manual",
    created_at: "2026-12-13T10:41:00+05:30",
    updated_at: "2026-12-13T10:41:00+05:30",
    ...overrides,
  };
}

const items = [
  task({
    id: overdueId,
    title: "Overdue agent task",
    deadline: "2026-12-13T23:59:00+05:30",
    state: "inbox",
    is_ai: true,
    source: "assistant-bot",
    gates: ["missing_calendar"],
  }),
  task({}),
  task({
    id: "00000000-0000-0000-0000-0000000000a3",
    title: "Fresh inbox idea",
    state: "inbox",
    deadline: null,
  }),
];

let taskListUrls: string[] = [];
let stateBodies: unknown[] = [];

function wrap(children: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

beforeEach(() => {
  taskListUrls = [];
  stateBodies = [];
  server.use(
    http.get("/api/v1/settings", () =>
      HttpResponse.json({
        meta: [],
        json_schema: {},
        general: { timezone: "Asia/Kolkata", week_starts_on: 1 },
      }),
    ),
    http.get("/api/v1/tasks", ({ request }) => {
      taskListUrls.push(request.url);
      return HttpResponse.json({
        items,
        counts: {
          all: 2,
          inbox: 1,
          scheduled: 1,
          overdue: 1,
          backlog: 0,
          done: 0,
          by_agent: 1,
          auto_approved: 0,
        },
        next_cursor: null,
      });
    }),
    http.post("/api/v1/tasks/:id/state", async ({ request }) => {
      stateBodies.push(await request.clone().json());
      return HttpResponse.json({
        task: task({}),
        undo: { token: "tok-state", label: "Moved to backlog", expires_at: "2099-01-01T00:00:00Z" },
      });
    }),
  );
});

describe("groupTasks", () => {
  it("sections overdue tasks ahead of inbox and scheduled", () => {
    const sections = groupTasks(items as never[], new Date("2026-12-14T09:00:00+05:30"));
    expect(sections.map((s) => s.title)).toEqual([
      "OVERDUE",
      "INBOX — NEEDS EST / PRIORITY / CALENDAR",
      "SCHEDULED",
    ]);
  });
});

describe("TasksScreen", () => {
  it("renders counts, the overdue styling and the AI marker", async () => {
    render(wrap(<TasksScreen />));

    expect(await screen.findAllByText("Overdue agent task")).not.toHaveLength(0);
    expect(screen.getByText(/1 in inbox · 1 scheduled · 1 overdue/)).toBeInTheDocument();
    expect(screen.getAllByTestId("marker-ai")).not.toHaveLength(0);
    const overdueCells = screen
      .getAllByText(/Sun 13/)
      .filter((el) => el.className.includes("text-danger"));
    expect(overdueCells.length).toBeGreaterThan(0);
  });

  it("maps the Flagged tab to flagged=true", async () => {
    render(wrap(<TasksScreen />));
    fireEvent.click(await screen.findByRole("tab", { name: /Flagged/ }));

    await waitFor(() => expect(taskListUrls.some((u) => u.includes("flagged=true"))).toBe(true));
  });

  it("swiping a mobile card left moves the task to backlog with undo", async () => {
    render(wrap(<TasksScreen />));
    const card = await screen.findByTestId(`task-card-${scheduledId}`);
    fireEvent.touchStart(card, { touches: [{ clientX: 200 }] });
    fireEvent.touchEnd(card, { changedTouches: [{ clientX: 100 }] });

    await waitFor(() => expect(stateBodies).toEqual([{ state: "backlog" }]));
  });
});
