import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it } from "vitest";
import { server } from "@/test/msw/server";
import { ReviewPanel } from "./index";
import { dependentCount, uncheckWithDependents } from "./closure";
import type { PlanRun } from "@/api/hooks/usePlanActions";

const TZ = "Asia/Kolkata";
const RUN_ID = "11111111-1111-1111-1111-111111111111";

function change(id: string, overrides: Record<string, unknown> = {}) {
  return {
    id,
    kind: "move",
    group_key: id,
    ref_type: "task",
    ref_id: "t1",
    placement_id: null,
    block_kind: "task_chunk",
    title: `Task ${id}`,
    from_interval: { start: "2026-12-14T09:00:00+05:30", end: "2026-12-14T10:00:00+05:30" },
    to_interval: { start: "2026-12-14T11:00:00+05:30", end: "2026-12-14T12:00:00+05:30" },
    cross_day: false,
    delta_min: 60,
    rule: "plan.move",
    reason: "Priority",
    why: ["High priority"],
    classification: "ask",
    requires: [],
    meta: {},
    task_id: "t1",
    ...overrides,
  };
}

function run(changes: ReturnType<typeof change>[]): PlanRun {
  return {
    id: RUN_ID,
    status: "proposed",
    trigger: "manual",
    started_at: "2026-12-14T09:41:00+05:30",
    changes: changes as never,
    flags: [],
    summary: {
      create: 0,
      move: changes.length,
      resize: 0,
      delete: 0,
      safe: 0,
      ask: changes.length,
      flags: 0,
    },
    auto_applied_count: 0,
    error: null,
  };
}

function wrap(children: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

let applyBodies: unknown[] = [];
let rejectBodies: unknown[] = [];

beforeEach(() => {
  applyBodies = [];
  rejectBodies = [];
  server.use(
    http.get("/api/v1/settings", () =>
      HttpResponse.json({
        block_rules: { auto_apply_safe: false },
        meta: { block_rules: { version: 3 } },
      }),
    ),
    http.post("/api/v1/plan/apply", async ({ request }) => {
      applyBodies.push(await request.clone().json());
      return HttpResponse.json({});
    }),
    http.post("/api/v1/plan/reject", async ({ request }) => {
      rejectBodies.push(await request.clone().json());
      return HttpResponse.json({});
    }),
    http.post("/api/v1/tasks/:id/defer", () =>
      HttpResponse.json({
        undo: { token: "t", label: "Deferred", expires_at: "2099-01-01T00:00:00Z" },
      }),
    ),
  );
});

describe("requires closure", () => {
  const changes = [
    { id: "a", requires: [] as string[] },
    { id: "b", requires: ["a"] },
    { id: "c", requires: ["b"] },
    { id: "d", requires: [] as string[] },
  ];

  it("unchecking a prerequisite pulls transitive dependents down", () => {
    const next = uncheckWithDependents(changes, new Set(), "a");
    expect([...next].sort()).toEqual(["a", "b", "c"]);
    expect(dependentCount(changes, new Set(), "a")).toBe(2);
    expect(dependentCount(changes, new Set(), "d")).toBe(0);
  });
});

describe("ReviewPanel", () => {
  it("unchecking shows the dependent note and shrinks the apply count", async () => {
    render(
      wrap(
        <ReviewPanel
          run={run([change("a"), change("b", { requires: ["a"] })])}
          timeZone={TZ}
          onClose={() => {}}
        />,
      ),
    );
    fireEvent.click(await screen.findByRole("checkbox", { name: /MOVED Task a/ }));
    expect(await screen.findByText(/Also unchecks 1 dependent/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Apply 0 changes" })).toBeDisabled();
  });

  it("Not now rejects exactly one change id", async () => {
    render(
      wrap(<ReviewPanel run={run([change("a"), change("b")])} timeZone={TZ} onClose={() => {}} />),
    );
    fireEvent.click(await screen.findByLabelText(/Details for Task a/));
    fireEvent.click(screen.getByRole("button", { name: "Not now" }));
    await waitFor(() => expect(rejectBodies).toEqual([{ plan_run_id: RUN_ID, change_ids: ["a"] }]));
  });

  it("Apply needs the confirm dialog, then posts accept + confirm", async () => {
    render(wrap(<ReviewPanel run={run([change("a")])} timeZone={TZ} onClose={() => {}} />));
    fireEvent.click(await screen.findByRole("button", { name: "Apply 1 change" }));
    expect(applyBodies).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Apply 1 change" }));
    await waitFor(() =>
      expect(applyBodies).toEqual([{ plan_run_id: RUN_ID, accept: ["a"], confirm: true }]),
    );
  });
});
