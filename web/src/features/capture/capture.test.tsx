import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { server } from "@/test/msw/server";
import { CaptureSheet } from "./CaptureSheet";

const push = vi.fn();
vi.mock("next/navigation", () => ({
  usePathname: () => "/tasks",
  useRouter: () => ({ push, replace: push, prefetch: vi.fn(), back: vi.fn(), refresh: vi.fn() }),
}));

const settings = {
  meta: [],
  json_schema: {},
  general: { timezone: "Asia/Kolkata", week_starts_on: 1 },
  task_defaults: {
    subject_key: null,
    priority_key: null,
    effort_key: "medium",
    split_key: "none",
    inference: {
      priority_words: {
        high: ["high", "urgent", "p1", "!!"],
        medium: ["med", "medium", "p2"],
        low: ["low", "p3"],
      },
      deadline_time: "23:59:00",
    },
  },
  block_rules: { slot_granularity_min: 5 },
  llm: { enabled: false },
  vocabulary: [
    { kind: "priority", key: "high", label: "High", enabled: true, meta: {} },
    { kind: "priority", key: "medium", label: "Medium", enabled: true, meta: {} },
    { kind: "priority", key: "low", label: "Low", enabled: true, meta: {} },
    { kind: "effort", key: "deep", label: "Deep", enabled: true, meta: {} },
    { kind: "split_mode", key: "none", label: "No split", enabled: true, meta: {} },
    {
      kind: "subject",
      key: "cybersec",
      label: "cybersec",
      enabled: true,
      meta: {
        keywords: ["cyber", "cybersec"],
        default_calendar: "Learnings",
        default_effort: "high",
      },
    },
  ],
};

let createBodies: Record<string, unknown>[] = [];
let parseCalls = 0;
let planRuns = 0;

function wrap(children: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

beforeEach(() => {
  push.mockClear();
  createBodies = [];
  parseCalls = 0;
  planRuns = 0;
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
    http.get("/api/v1/settings", () => HttpResponse.json(settings)),
    http.get("/api/v1/calendars", () =>
      HttpResponse.json([
        { id: "cal-learnings", google_calendar_id: "learnings", summary: "Learnings" },
      ]),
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
    http.post("/api/v1/capture/parse", async () => {
      parseCalls += 1;
      return HttpResponse.json({ draft: {}, llm_used: false, llm_error: null });
    }),
    http.post("/api/v1/tasks", async ({ request }) => {
      createBodies.push((await request.clone().json()) as Record<string, unknown>);
      return HttpResponse.json({ id: "task-new", title: "DBMS revision" });
    }),
    http.post("/api/v1/plan/run", () => {
      planRuns += 1;
      return HttpResponse.json({ id: "run-1", status: "proposed" });
    }),
  );
});

describe("CaptureSheet", () => {
  it("parses the NL line into fields and chips locally, with no parse request while typing", async () => {
    render(wrap(<CaptureSheet open onOpenChange={() => {}} />));

    const input = await screen.findByLabelText("Capture a task in natural language");
    fireEvent.change(input, { target: { value: "2h DBMS revision before friday, high" } });

    await waitFor(() => expect(screen.getByLabelText("Title")).toHaveValue("DBMS revision"));
    expect(screen.getByLabelText("Estimate")).toHaveValue("2h");
    expect(screen.getByRole("button", { name: /Clear Est 2h/ })).toBeInTheDocument();
    expect(parseCalls).toBe(0);
  });

  it("Enter saves the parsed task", async () => {
    render(wrap(<CaptureSheet open onOpenChange={() => {}} />));
    const input = await screen.findByLabelText("Capture a task in natural language");
    fireEvent.change(input, { target: { value: "2h DBMS revision before friday, high" } });
    await waitFor(() => expect(screen.getByLabelText("Title")).toHaveValue("DBMS revision"));

    fireEvent.click(screen.getByRole("button", { name: /Save Enter/ }));

    await waitFor(() => expect(createBodies).toHaveLength(1));
    expect(createBodies[0]).toMatchObject({
      title: "DBMS revision",
      est_min: 120,
      priority_key: "high",
      state: "inbox",
    });
  });

  it("⌘Enter saves and runs the plan, opening review", async () => {
    render(wrap(<CaptureSheet open onOpenChange={() => {}} />));
    const input = await screen.findByLabelText("Capture a task in natural language");
    fireEvent.change(input, { target: { value: "2h DBMS revision before friday, high" } });
    await waitFor(() => expect(screen.getByLabelText("Title")).toHaveValue("DBMS revision"));

    fireEvent.keyDown(input, { key: "Enter", metaKey: true });

    await waitFor(() => expect(createBodies).toHaveLength(1));
    await waitFor(() => expect(planRuns).toBe(1));
    expect(push).toHaveBeenCalledWith("/tasks?review=1");
  });
});
