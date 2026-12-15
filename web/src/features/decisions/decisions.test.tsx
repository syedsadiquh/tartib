import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it } from "vitest";
import { server } from "@/test/msw/server";
import { DecisionsScreen } from "./index";

const TASK_ID = "11111111-1111-1111-1111-111111111111";
const PROP_ID = "22222222-2222-2222-2222-222222222222";

function flag(group: string, overrides: Record<string, unknown> = {}) {
  return {
    group,
    code: group === "overload" ? "OVERLOAD" : `X_${group}`,
    subject_type: "task",
    subject_id: TASK_ID,
    title: "W2D4: IDOR practice",
    detail: "",
    needed_min: 210,
    placed_min: 180,
    short_min: 30,
    deadline: "2026-12-18T18:30:00+05:30",
    levers: ["push_deadline"],
    blocked_by: [],
    ...overrides,
  };
}

function wrap(children: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

let leverApplies: unknown[] = [];
let patches: unknown[] = [];
let approvals: string[] = [];

beforeEach(() => {
  leverApplies = [];
  patches = [];
  approvals = [];
  server.use(
    http.get("/api/v1/settings", () =>
      HttpResponse.json({ general: { timezone: "Asia/Kolkata" }, vocabulary: [], meta: {} }),
    ),
    http.get("/api/v1/agent/proposals", () =>
      HttpResponse.json({
        proposals: [
          {
            id: PROP_ID,
            token_id: "tok",
            scope: "tasks",
            kind: "create",
            summary: "Add “Buy milk”",
            payload: {},
            status: "pending",
            created_at: "2026-12-14T09:00:00+05:30",
          },
        ],
      }),
    ),
    http.post(`/api/v1/agent/proposals/${PROP_ID}/approve`, () => {
      approvals.push(PROP_ID);
      return HttpResponse.json({ proposal: { id: PROP_ID }, result: null });
    }),
    http.get(`/api/v1/decisions/${TASK_ID}/levers`, () =>
      HttpResponse.json({
        task_id: TASK_ID,
        levers: [
          {
            lever: "push_deadline",
            label: "Push the deadline",
            params: { days: 1 },
            effect_text: "Due Friday instead",
            clears_flag: true,
            cost_text: "1 day later",
          },
        ],
      }),
    ),
    http.post(`/api/v1/decisions/${TASK_ID}/lever`, async ({ request }) => {
      leverApplies.push(await request.clone().json());
      return HttpResponse.json({
        result: {},
        undo: { token: "t", label: "Deadline pushed", expires_at: "2099-01-01T00:00:00Z" },
      });
    }),
    http.get(`/api/v1/tasks/${TASK_ID}`, () =>
      HttpResponse.json({
        id: TASK_ID,
        title: "W2D4: IDOR practice",
        notes: "",
        est_min: null,
        priority_key: null,
        calendar_id: null,
        subject_key: null,
        state: "inbox",
        placements: [],
      }),
    ),
    http.patch(`/api/v1/tasks/${TASK_ID}`, async ({ request }) => {
      const body = await request.clone().json();
      patches.push(body);
      return HttpResponse.json({ id: TASK_ID, ...(body as object) });
    }),
    http.get("/api/v1/calendars", () =>
      HttpResponse.json([{ id: "cal1", summary: "Tasks & Todos" }]),
    ),
  );
});

function decisionsHandler(flags: ReturnType<typeof flag>[]) {
  return http.get("/api/v1/decisions", () =>
    HttpResponse.json({
      flags,
      import_batches_pending: 0,
      agent_proposals_pending: 1,
      counts: {},
    }),
  );
}

describe("DecisionsScreen", () => {
  it("renders overload numbers and applies a lazily-loaded lever", async () => {
    server.use(decisionsHandler([flag("overload")]));
    render(wrap(<DecisionsScreen />));

    expect(await screen.findByText(/FLAGGED/)).toBeInTheDocument();
    expect(document.body.textContent).toContain("needs 3h 30m");
    expect(document.body.textContent).toContain("30m short");

    fireEvent.click(screen.getByRole("button", { name: "Show levers" }));
    expect(await screen.findByText(/Push the deadline/)).toBeInTheDocument();
    expect(screen.getByText(/clears the flag/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Apply" }));
    await waitFor(() =>
      expect(leverApplies).toEqual([{ lever: "push_deadline", params: { days: 1 } }]),
    );
  });

  it("needs-fields card saves an estimate inline", async () => {
    server.use(decisionsHandler([flag("needs_fields", { code: "TASK_BLOCKED_MISSING_FIELDS" })]));
    render(wrap(<DecisionsScreen />));

    const input = await screen.findByLabelText(/Estimate minutes/);
    fireEvent.change(input, { target: { value: "90" } });
    fireEvent.blur(input);
    await waitFor(() => expect(patches).toEqual([{ est_min: 90 }]));
  });

  it("agent proposal approve posts to the approve endpoint", async () => {
    server.use(decisionsHandler([]));
    render(wrap(<DecisionsScreen />));

    fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
    await waitFor(() => expect(approvals).toEqual([PROP_ID]));
  });

  it("empty state when nothing is pending", async () => {
    server.use(
      http.get("/api/v1/agent/proposals", () => HttpResponse.json({ proposals: [] })),
      decisionsHandler([]),
    );
    render(wrap(<DecisionsScreen />));
    expect(await screen.findByText("Nothing needs you. The plan is honest.")).toBeInTheDocument();
  });
});
