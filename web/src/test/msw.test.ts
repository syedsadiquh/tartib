import { describe, expect, it } from "vitest";

/** Proves the MSW boundary itself works before any feature test leans on it. */
describe("msw", () => {
  it("serves /api/v1/health from the default handlers", async () => {
    const response = await fetch("/api/v1/health");

    expect(response.ok).toBe(true);
    await expect(response.json()).resolves.toEqual({ status: "ok" });
  });
});
