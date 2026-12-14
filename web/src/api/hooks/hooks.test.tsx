import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { describe, expect, it } from "vitest";
import { ApiError } from "../client";
import { useHabits } from "./useHabits";
import { readTimezone, useMe, useTimezone } from "./useMe";
import { usePrayers } from "./usePrayers";
import { useToday, useWeek } from "./useSchedule";
import { useTask, useTasks } from "./useTasks";
import { server } from "@/test/msw/server";

/**
 * Hook tests run against MSW, not a stubbed module: the request goes through the
 * real client, the real middleware and a real Response, so a hook that forgets to
 * pass a filter fails here rather than in the browser.
 */

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

const requests: URL[] = [];
server.events.on("request:start", ({ request }) => requests.push(new URL(request.url)));

const todayPayload = { day: "2026-12-14", blocks: [{ id: "b_1", title: "Asr" }] };

describe("schedule hooks", () => {
  it("loads today", async () => {
    server.use(http.get("/api/v1/today", () => HttpResponse.json(todayPayload)));

    const { result } = renderHook(() => useToday(), { wrapper });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data).toEqual(todayPayload);
  });

  it("asks for the week it was given, and caches each week separately", async () => {
    requests.length = 0;
    server.use(http.get("/api/v1/week", () => HttpResponse.json({ days: [] })));

    const first = renderHook(() => useWeek("2026-12-14"), { wrapper });
    await waitFor(() => expect(first.result.current.isSuccess).toBe(true));

    const second = renderHook(() => useWeek("2026-12-21"), { wrapper });
    await waitFor(() => expect(second.result.current.isSuccess).toBe(true));

    const froms = requests
      .filter((url) => url.pathname === "/api/v1/week")
      .map((url) => url.searchParams.get("from"));
    expect(froms).toEqual(["2026-12-14", "2026-12-21"]);
  });
});

describe("task hooks", () => {
  it("sends the list's filters to the server instead of filtering locally", async () => {
    requests.length = 0;
    server.use(http.get("/api/v1/tasks", () => HttpResponse.json({ items: [], counts: {} })));

    const { result } = renderHook(
      () => useTasks({ q: "dbms", status: "inbox", category: "study" }),
      { wrapper },
    );

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    const url = requests.find((candidate) => candidate.pathname === "/api/v1/tasks");
    expect(url?.searchParams.get("q")).toBe("dbms");
    expect(url?.searchParams.get("state")).toBe("inbox");
    expect(url?.searchParams.get("subject")).toBe("study");
  });

  it("does not request a task it was not given", async () => {
    requests.length = 0;
    server.use(
      http.get("/api/v1/tasks/:id", () => HttpResponse.json({ id: "t_1", title: "Revise" })),
    );

    const { result } = renderHook(() => useTask(undefined), { wrapper });

    // Give any erroneous fetch a chance to happen before asserting it did not.
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(result.current.fetchStatus).toBe("idle");
    expect(requests.filter((url) => url.pathname.startsWith("/api/v1/tasks/"))).toHaveLength(0);
  });

  it("surfaces the API's error code on the query", async () => {
    server.use(
      http.get("/api/v1/habits", () =>
        HttpResponse.json({ error: { code: "HABIT_BROKEN", message: "Nope." } }, { status: 422 }),
      ),
    );

    const { result } = renderHook(() => useHabits(), { wrapper });

    await waitFor(() => expect(result.current.isError).toBe(true));
    const error = result.current.error as ApiError;
    expect(error).toBeInstanceOf(ApiError);
    expect(error.code).toBe("HABIT_BROKEN");
    expect(error.status).toBe(422);
  });
});

describe("prayers", () => {
  it("passes the day it was asked for", async () => {
    requests.length = 0;
    server.use(http.get("/api/v1/prayers", () => HttpResponse.json({ prayers: [] })));

    const { result } = renderHook(() => usePrayers("2026-12-15"), { wrapper });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    const url = requests.find((candidate) => candidate.pathname === "/api/v1/prayers");
    expect(url?.searchParams.get("date")).toBe("2026-12-15");
  });
});

describe("settings and timezone", () => {
  it("reads the timezone out of the settings sections", () => {
    expect(readTimezone({ general: { timezone: "Asia/Kolkata" } })).toBe("Asia/Kolkata");
  });

  it("ignores a section that is missing or the wrong shape", () => {
    expect(readTimezone({})).toBeUndefined();
    expect(readTimezone({ general: {} })).toBeUndefined();
    expect(readTimezone({ general: { timezone: 42 } })).toBeUndefined();
    expect(readTimezone(undefined)).toBeUndefined();
  });

  it("falls back to the device zone until settings arrive", async () => {
    server.use(
      http.get("/api/v1/settings", () => HttpResponse.json({ meta: {}, json_schema: {} })),
    );

    const { result } = renderHook(() => useTimezone(), { wrapper });

    await waitFor(() =>
      expect(result.current).toBe(Intl.DateTimeFormat().resolvedOptions().timeZone),
    );
  });

  it("uses the settings zone once they load", async () => {
    server.use(
      http.get("/api/v1/settings", () =>
        HttpResponse.json({ meta: {}, json_schema: {}, general: { timezone: "Asia/Kolkata" } }),
      ),
    );

    const { result } = renderHook(() => useTimezone(), { wrapper });

    await waitFor(() => expect(result.current).toBe("Asia/Kolkata"));
  });

  it("loads the signed-in user", async () => {
    server.use(
      http.get("/api/v1/auth/me", () => HttpResponse.json({ id: "u_1", email: "me@example.com" })),
    );

    const { result } = renderHook(() => useMe(), { wrapper });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data).toMatchObject({ id: "u_1" });
  });
});
