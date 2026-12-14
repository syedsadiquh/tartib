import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it } from "vitest";
import { server } from "@/test/msw/server";
import { TaskDetailDrawer } from "./TaskDetailDrawer";

const taskId = "00000000-0000-0000-0000-0000000000d1";
const subtaskId = "00000000-0000-0000-0000-0000000000d2";

const task = {
  id: taskId,
  title: "W2D4 IDOR practice",
  notes: "",
  est_min: 210,
  priority_key: "high",
  deadline: "2026-12-18T23:59:00+05:30",
  effort_key: "deep",
  split_key: "allowed",
  subject_key: "cybersec",
  calendar_id: "cal-learnings",
  calendar_inferred: true,
  min_chunk_min: 30,
  state: "scheduled",
  logged_min: 40,
  remaining_min: 170,
  completed_at: null,
  deferred_until: null,
  flag: {
    code: "overload",
    detail:
      "Thu 18:30 held by Gym. Gym would compress to its 60m minimum and still not free enough.",
    short_min: 30,
    raised_at: "2026-12-14T09:00:00+05:30",
    levers: [],
  },
  gates: [],
  subtasks: [
    { id: subtaskId, name: "Recon", weight_min: 40, sort: 1, done: true, dropped: false },
    {
      id: "00000000-0000-0000-0000-0000000000d3",
      name: "Exploit",
      weight_min: 170,
      sort: 2,
      done: false,
      dropped: false,
    },
  ],
  depends_on: [],
  placements: [
    {
      id: "p1",
      kind: "task_chunk",
      start: "2026-12-17T18:30:00+05:30",
      end: "2026-12-17T20:30:00+05:30",
      minutes: 120,
      calendar_id: "cal-learnings",
      calendar_color: "#039be5",
      pinned: false,
      chunk_index: 1,
      chunk_count: 2,
    },
  ],
  next_block: {
    id: "p1",
    kind: "task_chunk",
    start: "2026-12-17T18:30:00+05:30",
    end: "2026-12-17T20:30:00+05:30",
    minutes: 120,
    calendar_id: "cal-learnings",
    calendar_color: "#039be5",
    pinned: false,
    chunk_index: 1,
    chunk_count: 2,
  },
  created_by: "user",
  created_auto_approved: false,
  updated_by: "user",
  updated_auto_approved: false,
  is_ai: false,
  is_auto: false,
  source: "manual",
  created_at: "2026-12-13T10:41:00+05:30",
  updated_at: "2026-12-13T10:41:00+05:30",
};

let toggleCalls = 0;
let patchBodies: Record<string, unknown>[] = [];

function wrap(children: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

beforeEach(() => {
  toggleCalls = 0;
  patchBodies = [];
  server.use(
    http.get("/api/v1/settings", () =>
      HttpResponse.json({
        meta: [],
        json_schema: {},
        general: { timezone: "Asia/Kolkata", week_starts_on: 1 },
        vocabulary: [
          { kind: "effort", key: "deep", label: "Deep", enabled: true, meta: { buffer_min: 15 } },
          { kind: "effort", key: "light", label: "Light", enabled: true, meta: {} },
          { kind: "split_mode", key: "allowed", label: "Allowed", enabled: true, meta: {} },
          { kind: "subject", key: "cybersec", label: "cybersec", enabled: true, meta: {} },
        ],
      }),
    ),
    http.get("/api/v1/calendars", () =>
      HttpResponse.json([{ id: "cal-learnings", summary: "Learnings" }]),
    ),
    http.get("/api/v1/tasks", () =>
      HttpResponse.json({
        items: [],
        counts: {
          all: 0,
          inbox: 0,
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
    http.get("/api/v1/tasks/:id", () => HttpResponse.json(task)),
    http.get("/api/v1/activity", () =>
      HttpResponse.json({
        items: [
          {
            id: 1,
            ts: "2026-12-14T09:41:00+05:30",
            entity_type: "task",
            entity_id: taskId,
            kind: "move",
            summary: "engine → Thu 18:30",
            data: {},
            actor: "engine",
            is_ai: false,
            auto_approved: false,
          },
        ],
      }),
    ),
    http.post("/api/v1/tasks/:id/subtasks/:subId/toggle", () => {
      toggleCalls += 1;
      return HttpResponse.json({
        task,
        undo: { token: "t", label: "Undone", expires_at: "2099-01-01T00:00:00Z" },
      });
    }),
    http.patch("/api/v1/tasks/:id", async ({ request }) => {
      patchBodies.push((await request.clone().json()) as Record<string, unknown>);
      return HttpResponse.json(task);
    }),
  );
});

describe("TaskDetailDrawer", () => {
  it("renders subtasks, placement, the blocker and history", async () => {
    render(wrap(<TaskDetailDrawer taskId={taskId} onClose={() => {}} />));

    expect(await screen.findByLabelText("Task title")).toHaveValue("W2D4 IDOR practice");
    expect(screen.getByText(/weights 40 \+ 170 = 210 of 210/)).toBeInTheDocument();
    expect(screen.getAllByText(/Thu 18:30/).length).toBeGreaterThan(0);
    expect(screen.getByText(/held by Gym/)).toBeInTheDocument();
    expect(await screen.findByText("engine → Thu 18:30")).toBeInTheDocument();
  });

  it("toggles a subtask through the API", async () => {
    render(wrap(<TaskDetailDrawer taskId={taskId} onClose={() => {}} />));
    fireEvent.click(await screen.findByLabelText("Toggle Recon"));

    await waitFor(() => expect(toggleCalls).toBe(1));
  });

  it("saves a property change via PATCH", async () => {
    render(wrap(<TaskDetailDrawer taskId={taskId} onClose={() => {}} />));
    fireEvent.change(await screen.findByLabelText("Effort"), { target: { value: "light" } });

    await waitFor(() => expect(patchBodies).toContainEqual({ effort_key: "light" }));
  });
});
