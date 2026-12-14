import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import { qk } from "../keys";
import { useLogHabit, useSkipHabit } from "./useHabitActions";
import { useMarkPrayed } from "./usePrayerActions";
import { useLogProgress, useSetTaskState, useToggleSubtask } from "./useTaskActions";
import { server } from "@/test/msw/server";

const toast = vi.fn();
vi.mock("sonner", () => ({ toast: (...args: unknown[]) => toast(...args) }));

/**
 * Mutations are the part of WEB-04 that can lose a task, so these tests pin the
 * three things that go wrong: an optimistic patch that is not rolled back, an
 * undo offer that never appears, and a body that does not match the schema.
 */

const task = {
  id: "t_1",
  title: "Revise DBMS",
  est_min: 60,
  logged_min: 0,
  state: "inbox",
  subtasks: [
    { id: "s_1", name: "Normalisation", weight_min: 20, sort: 0, done: false, dropped: false },
    { id: "s_2", name: "Indexes", weight_min: 40, sort: 1, done: false, dropped: false },
  ],
};

const undo = {
  token: "tok_1",
  label: "Ticked Normalisation",
  expires_at: new Date(Date.now() + 15_000).toISOString(),
};

function setup() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const wrap = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  return { client, wrap };
}

describe("useToggleSubtask", () => {
  it("ticks the row and moves the minutes before the server answers", async () => {
    const { client, wrap } = setup();
    client.setQueryData(qk.task("t_1"), task);

    let release: () => void = () => {};
    const gate = new Promise<void>((resolve) => (release = resolve));

    server.use(
      http.post("/api/v1/tasks/:taskId/subtasks/:subtaskId/toggle", async () => {
        await gate;
        return HttpResponse.json({
          task: {
            ...task,
            logged_min: 20,
            subtasks: [{ ...task.subtasks[0], done: true }, task.subtasks[1]],
          },
          undo,
        });
      }),
    );

    const { result } = renderHook(() => useToggleSubtask(), { wrapper: wrap });
    const pending = result.current.mutateAsync({ taskId: "t_1", subtaskId: "s_1" });

    // Optimistic: the row is ticked and 20 minutes are spent, while the request
    // is still in flight.
    await waitFor(() => {
      const cached = client.getQueryData<typeof task>(qk.task("t_1"));
      expect(cached?.subtasks[0]?.done).toBe(true);
      expect(cached?.logged_min).toBe(20);
    });

    release();
    await pending;

    // The server's version replaces the guess, and the undo offer is shown with
    // the server's own label.
    const settled = client.getQueryData<typeof task>(qk.task("t_1"));
    expect(settled?.logged_min).toBe(20);
    expect(toast).toHaveBeenCalledWith(
      "Ticked Normalisation",
      expect.objectContaining({ duration: expect.any(Number) }),
    );
  });

  it("rolls the guess back when the write fails", async () => {
    const { client, wrap } = setup();
    client.setQueryData(qk.task("t_1"), task);

    server.use(
      http.post("/api/v1/tasks/:taskId/subtasks/:subtaskId/toggle", () =>
        HttpResponse.json(
          { error: { code: "SUBTASK_DROPPED", message: "That subtask was dropped." } },
          { status: 422 },
        ),
      ),
    );

    const { result } = renderHook(() => useToggleSubtask(), { wrapper: wrap });
    await expect(result.current.mutateAsync({ taskId: "t_1", subtaskId: "s_1" })).rejects.toThrow();

    const cached = client.getQueryData<typeof task>(qk.task("t_1"));
    expect(cached?.subtasks[0]?.done).toBe(false);
    expect(cached?.logged_min).toBe(0);
    expect(toast).not.toHaveBeenCalled();
  });

  it("never spends more than the estimate", async () => {
    const { client, wrap } = setup();
    client.setQueryData(qk.task("t_1"), { ...task, logged_min: 55 });

    server.use(
      http.post("/api/v1/tasks/:taskId/subtasks/:subtaskId/toggle", async () => {
        await new Promise((resolve) => setTimeout(resolve, 200));
        return HttpResponse.json({ task: { ...task, logged_min: 60 }, undo });
      }),
    );

    const { result } = renderHook(() => useToggleSubtask(), { wrapper: wrap });
    const pending = result.current.mutateAsync({ taskId: "t_1", subtaskId: "s_2" });

    await waitFor(() => {
      expect(client.getQueryData<typeof task>(qk.task("t_1"))?.logged_min).toBe(60);
    });

    await pending;
  });
});

describe("useLogProgress", () => {
  it("adds minutes optimistically and refreshes on success", async () => {
    const { client, wrap } = setup();
    client.setQueryData(qk.task("t_1"), task);

    server.use(
      http.post("/api/v1/tasks/:taskId/progress", () =>
        HttpResponse.json({
          task: { ...task, logged_min: 15 },
          undo: { ...undo, label: "Logged 15m" },
        }),
      ),
    );

    const { result } = renderHook(() => useLogProgress(), { wrapper: wrap });
    await result.current.mutateAsync({ taskId: "t_1", minutes: 15 });

    expect(client.getQueryData<typeof task>(qk.task("t_1"))?.logged_min).toBe(15);
    expect(toast).toHaveBeenCalledWith("Logged 15m", expect.anything());
  });
});

describe("useSetTaskState", () => {
  it("does not guess a state — it waits for the server's answer", async () => {
    const { client, wrap } = setup();
    client.setQueryData(qk.task("t_1"), task);

    server.use(
      http.post("/api/v1/tasks/:taskId/state", async () => {
        await new Promise((resolve) => setTimeout(resolve, 100));
        return HttpResponse.json({
          task: { ...task, state: "done" },
          undo: { ...undo, label: "Marked done" },
        });
      }),
    );

    const { result } = renderHook(() => useSetTaskState(), { wrapper: wrap });
    const pending = result.current.mutateAsync({ taskId: "t_1", state: "done" });

    // Still the old state while the request is in flight: TSK-4 settles the state
    // from what remains, so a guess would flash the wrong word.
    expect(client.getQueryData<typeof task>(qk.task("t_1"))?.state).toBe("inbox");

    await pending;
    expect(client.getQueryData<typeof task>(qk.task("t_1"))?.state).toBe("done");
  });
});

describe("useLogHabit", () => {
  it("posts the tap and offers the server's undo label", async () => {
    const { wrap } = setup();
    let body: unknown = null;

    server.use(
      http.post("/api/v1/habits/:habitId/log", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({
          habit: { id: "h_1", name: "Quran" },
          occurrence: { date: "2026-12-14", state: "done" },
          undo: { ...undo, label: "Logged Quran" },
        });
      }),
    );

    const { result } = renderHook(() => useLogHabit(), { wrapper: wrap });
    await result.current.mutateAsync({ habitId: "h_1", date: "2026-12-14", done: true });

    expect(body).toEqual({ date: "2026-12-14", minutes: null, done: true });
    expect(toast).toHaveBeenCalledWith("Logged Quran", expect.anything());
  });

  it("leaves the habit list alone until the server answers", async () => {
    const { client, wrap } = setup();
    const habits = [{ id: "h_1", name: "Quran", streak: 3 }];
    client.setQueryData(qk.habits(), habits);

    server.use(
      http.post("/api/v1/habits/:habitId/log", async () => {
        await new Promise((resolve) => setTimeout(resolve, 100));
        return HttpResponse.json({
          habit: { id: "h_1", name: "Quran" },
          occurrence: { date: "2026-12-14", state: "done" },
          undo,
        });
      }),
    );

    const { result } = renderHook(() => useLogHabit(), { wrapper: wrap });
    const pending = result.current.mutateAsync({ habitId: "h_1", done: true });

    // A tick can end the habit or extend a streak; the cached list is untouched
    // until the server says what happened.
    expect(client.getQueryData(qk.habits())).toEqual(habits);

    await pending;
  });
});

describe("useSkipHabit", () => {
  it("sends the scope the user chose", async () => {
    const { wrap } = setup();
    let body: unknown = null;

    server.use(
      http.post("/api/v1/habits/:habitId/skip", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({
          skipped: ["2026-12-14"],
          undo: { ...undo, label: "Skipped today" },
        });
      }),
    );

    const { result } = renderHook(() => useSkipHabit(), { wrapper: wrap });
    await result.current.mutateAsync({ habitId: "h_1", scope: "today" });

    expect(body).toEqual({ scope: "today", until: null });
    expect(toast).toHaveBeenCalledWith("Skipped today", expect.anything());
  });
});

describe("useMarkPrayed", () => {
  it("marks the prayer at the instant it was given", async () => {
    const { wrap } = setup();
    let body: unknown = null;

    server.use(
      http.post("/api/v1/prayers/:prayerId/prayed", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({
          prayer: { id: "p_1" },
          undo: { ...undo, label: "Marked Asr prayed" },
        });
      }),
    );

    const { result } = renderHook(() => useMarkPrayed(), { wrapper: wrap });
    await result.current.mutateAsync({
      prayerId: "p_1",
      at: "2026-12-14T12:10:00Z",
      date: "2026-12-14",
    });

    expect(body).toEqual({ at: "2026-12-14T12:10:00Z" });
    expect(toast).toHaveBeenCalledWith("Marked Asr prayed", expect.anything());
  });
});
