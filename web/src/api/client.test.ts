import { describe, expect, it, vi } from "vitest";
import {
  ApiError,
  createApiClient,
  IDEMPOTENCY_HEADER,
  newIdempotencyKey,
  REQUESTED_WITH_HEADER,
  REQUESTED_WITH_VALUE,
} from "./client";
import { affectedByScheduleChange, qk } from "./keys";
import { makeQueryClient, QUERY_DEFAULTS } from "./queryClient";

/** A fetch that records the Request and answers with a fresh copy each time. */
function stubFetch(response: Response) {
  const calls: Request[] = [];
  const fetchImpl = async (input: Request) => {
    calls.push(input);
    // A Response body can only be read once; every call gets its own copy.
    return response.clone();
  };
  return { calls, fetchImpl };
}

/**
 * jsdom has no page origin, so `new Request("/api/v1/health")` cannot be built.
 * Production runs at `/`; tests give the client an absolute root.
 */
const TEST_BASE = "http://localhost";
const makeClient = (options: Parameters<typeof createApiClient>[0] = {}) =>
  createApiClient({ baseUrl: TEST_BASE, ...options });

/** The smallest body the generated schema accepts for a new task. */
const NEW_TASK = {
  title: "Revise DBMS",
  notes: "",
  state: "inbox" as const,
  depends_on: [],
  subtasks: [],
};

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });

describe("api client", () => {
  it("marks every request as ours", async () => {
    const { calls, fetchImpl } = stubFetch(json({ status: "ok" }));
    const client = makeClient({ fetch: fetchImpl });

    await client.GET("/api/v1/health");

    expect(calls).toHaveLength(1);
    expect(calls[0]?.headers.get(REQUESTED_WITH_HEADER)).toBe(REQUESTED_WITH_VALUE);
  });

  it("does not send an idempotency key on a read", async () => {
    const { calls, fetchImpl } = stubFetch(json({ status: "ok" }));
    const client = makeClient({ fetch: fetchImpl });

    await client.GET("/api/v1/health");

    expect(calls[0]?.headers.has(IDEMPOTENCY_HEADER)).toBe(false);
  });

  it("sends a fresh idempotency key on each write", async () => {
    const { calls, fetchImpl } = stubFetch(json({ ok: true }, 201));
    const client = makeClient({ fetch: fetchImpl });

    await client.POST("/api/v1/tasks", { body: NEW_TASK });
    await client.POST("/api/v1/tasks", { body: NEW_TASK });

    const first = calls[0]?.headers.get(IDEMPOTENCY_HEADER);
    const second = calls[1]?.headers.get(IDEMPOTENCY_HEADER);
    expect(first).toMatch(/^[0-9a-f-]{36}$/);
    expect(second).toMatch(/^[0-9a-f-]{36}$/);
    expect(first).not.toBe(second);
  });

  it("keeps an idempotency key the caller supplied", async () => {
    const { calls, fetchImpl } = stubFetch(json({ ok: true }, 201));
    const client = makeClient({ fetch: fetchImpl });

    await client.POST("/api/v1/tasks", {
      body: NEW_TASK,
      headers: { [IDEMPOTENCY_HEADER]: "replay-me" },
    });

    expect(calls[0]?.headers.get(IDEMPOTENCY_HEADER)).toBe("replay-me");
  });

  it("returns the parsed body on success", async () => {
    const { fetchImpl } = stubFetch(json({ status: "ok" }));
    const client = makeClient({ fetch: fetchImpl });

    const { data } = await client.GET("/api/v1/health");
    expect(data).toEqual({ status: "ok" });
  });

  it("throws the API's own error code, message and details", async () => {
    const { fetchImpl } = stubFetch(
      json(
        {
          error: {
            code: "TASK_NOT_FOUND",
            message: "No such task.",
            details: { task_id: "t_1" },
          },
        },
        404,
      ),
    );
    const client = makeClient({ fetch: fetchImpl });

    const error = await client
      .GET("/api/v1/tasks/{task_id}", {
        params: { path: { task_id: "t_1" } },
      })
      .catch((thrown: unknown) => thrown);

    expect(error).toBeInstanceOf(ApiError);
    const apiError = error as ApiError;
    expect(apiError.status).toBe(404);
    expect(apiError.code).toBe("TASK_NOT_FOUND");
    expect(apiError.message).toBe("No such task.");
    expect(apiError.details).toEqual({ task_id: "t_1" });
  });

  it("still fails usefully when the body is not the envelope", async () => {
    // A proxy or a crashed upstream answers HTML, not our error JSON.
    const { fetchImpl } = stubFetch(
      new Response("<html>Bad Gateway</html>", {
        status: 502,
        headers: { "Content-Type": "text/html" },
      }),
    );
    const client = makeClient({ fetch: fetchImpl });

    const error = (await client
      .GET("/api/v1/health")
      .catch((thrown: unknown) => thrown)) as ApiError;

    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(502);
    expect(error.code).toBe("UNEXPECTED_RESPONSE");
  });

  it("sends the user to sign in on a 401, remembering where they were", async () => {
    const onUnauthorized = vi.fn();
    const { fetchImpl } = stubFetch(
      json({ error: { code: "UNAUTHORIZED", message: "Sign in." } }, 401),
    );
    const client = makeClient({ fetch: fetchImpl, onUnauthorized });

    await client.GET("/api/v1/today").catch(() => {});

    expect(onUnauthorized).toHaveBeenCalledWith(window.location.pathname, window.location.search);
  });

  it("does not redirect on a 401 from an auth route", async () => {
    const onUnauthorized = vi.fn();
    const { fetchImpl } = stubFetch(
      json({ error: { code: "UNAUTHORIZED", message: "Bad link." } }, 401),
    );
    const client = makeClient({ fetch: fetchImpl, onUnauthorized });

    await client.GET("/api/v1/auth/me").catch(() => {});

    expect(onUnauthorized).not.toHaveBeenCalled();
  });
});

describe("idempotency keys", () => {
  it("are uuid v4 when the browser provides one", () => {
    expect(newIdempotencyKey()).toMatch(
      /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/,
    );
  });

  it("still produce a distinct key without crypto.randomUUID", () => {
    const original = crypto.randomUUID;
    // Plain http on a LAN address has no randomUUID at all.
    Object.defineProperty(crypto, "randomUUID", { value: undefined, configurable: true });
    try {
      const first = newIdempotencyKey();
      const second = newIdempotencyKey();
      expect(first).not.toBe(second);
      expect(first.startsWith("idem-")).toBe(true);
    } finally {
      Object.defineProperty(crypto, "randomUUID", { value: original, configurable: true });
    }
  });
});

describe("query keys", () => {
  it("share a root so one invalidate clears the cache", () => {
    expect(qk.today()[0]).toBe(qk.all[0]);
    expect(qk.tasks({ tab: "open" })[0]).toBe(qk.all[0]);
    expect(qk.settings()[0]).toBe(qk.all[0]);
  });

  it("distinguish a week by its start date but allow invalidating all of them", () => {
    expect(qk.week("2026-12-14")).not.toEqual(qk.week("2026-12-21"));
    expect(qk.week("2026-12-14").slice(0, 2)).toEqual(qk.weekAll().slice(0, 2));
  });

  it("drop empty filters so `{}` and `{q: undefined}` are the same key", () => {
    expect(qk.tasks({})).toEqual(qk.tasks({ q: undefined, tab: "" }));
    expect(qk.tasks({ q: "dbms" })).not.toEqual(qk.tasks({}));
  });

  it("invalidate the three derived views and the entity", () => {
    const keys = affectedByScheduleChange(qk.task("t_1"));
    expect(keys).toContainEqual(qk.today());
    expect(keys).toContainEqual(qk.weekAll());
    expect(keys).toContainEqual(qk.plan());
    expect(keys).toContainEqual(qk.task("t_1"));
  });
});

describe("query client defaults", () => {
  it("matches the plan's numbers", () => {
    const client = makeQueryClient();
    const queries = client.getDefaultOptions().queries;
    expect(queries?.staleTime).toBe(QUERY_DEFAULTS.staleTime);
    expect(queries?.staleTime).toBe(30_000);
    expect(queries?.refetchOnWindowFocus).toBe(true);
    expect(queries?.retry).toBe(1);
    expect(client.getDefaultOptions().mutations?.retry).toBe(0);
  });
});
