import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const toast = vi.fn();
vi.mock("sonner", () => ({ toast: (...args: unknown[]) => toast(...args) }));

const { UNDO_TOAST_DURATION, pendingUndo, resetPendingUndo, toastUndo, undoLast, undoRequest } =
  await import("./undo");

function actionOf(call: unknown[]): { label: string; onClick: () => Promise<void> } {
  const options = call[1] as { action: { label: string; onClick: () => Promise<void> } };
  return options.action;
}

function firstCall(): unknown[] {
  const call = toast.mock.calls[0];
  if (!call) throw new Error("toast was not called");
  return call;
}

function durationOf(call: unknown[]): number {
  return (call[1] as { duration: number }).duration;
}

describe("undo", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-14T10:00:00Z"));
    toast.mockClear();
    resetPendingUndo();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("offers the undo for ten seconds", () => {
    toastUndo("Task moved to 18:00", {
      token: "tok_1",
      expires_at: "2026-12-14T10:05:00Z",
    });

    expect(toast).toHaveBeenCalledTimes(1);
    expect(firstCall()[0]).toBe("Task moved to 18:00");
    // The token dies in five minutes, so ten seconds is the shorter bound.
    expect(durationOf(firstCall())).toBe(UNDO_TOAST_DURATION);
    expect(actionOf(firstCall()).label).toBe("Undo");
  });

  it("shortens the offer when the token expires first", () => {
    toastUndo("Task moved to 18:00", {
      token: "tok_2",
      expires_at: "2026-12-14T10:00:03Z",
    });

    expect(durationOf(firstCall())).toBe(3000);
  });

  it("does not offer an undo whose token has already expired", () => {
    toastUndo("Task moved to 18:00", {
      token: "tok_3",
      expires_at: "2026-12-14T09:59:00Z",
    });

    expect(toast).not.toHaveBeenCalled();
    expect(pendingUndo()).toBeNull();
  });

  it("posts the token and confirms", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true });
    vi.stubGlobal("fetch", fetchMock);
    const onUndone = vi.fn();

    toastUndo(
      "Task moved to 18:00",
      { token: "tok_4", expires_at: "2026-12-14T10:05:00Z" },
      onUndone,
    );

    await actionOf(firstCall()).onClick();

    expect(fetchMock).toHaveBeenCalledWith("/api/v1/undo/tok_4", {
      method: "POST",
      credentials: "same-origin",
    });
    expect(onUndone).toHaveBeenCalledTimes(1);
    expect(toast).toHaveBeenLastCalledWith("Undone");
  });

  it("says so instead of pretending when the token is gone", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false }));
    const onUndone = vi.fn();

    toastUndo(
      "Task moved to 18:00",
      { token: "tok_5", expires_at: "2026-12-14T10:05:00Z" },
      onUndone,
    );

    await actionOf(firstCall()).onClick();

    expect(onUndone).not.toHaveBeenCalled();
    expect(toast).toHaveBeenLastCalledWith("That change can no longer be undone");
  });

  it("undoes the most recent change from the keyboard", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true });
    vi.stubGlobal("fetch", fetchMock);

    toastUndo("Habit logged", { token: "tok_6", expires_at: "2026-12-14T10:05:00Z" });

    await expect(undoLast()).resolves.toBe(true);
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/undo/tok_6", {
      method: "POST",
      credentials: "same-origin",
    });

    // Nothing is pending twice.
    await expect(undoLast()).resolves.toBe(false);
  });

  it("forgets a pending undo once its window has passed", () => {
    toastUndo("Habit logged", { token: "tok_7", expires_at: "2026-12-14T10:00:02Z" });
    expect(pendingUndo()).not.toBeNull();

    vi.setSystemTime(new Date("2026-12-14T10:00:03Z"));
    expect(pendingUndo()).toBeNull();
  });

  it("surfaces a non-ok response from undoRequest", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false }));
    await expect(undoRequest("tok_8")).resolves.toBe(false);
  });
});
