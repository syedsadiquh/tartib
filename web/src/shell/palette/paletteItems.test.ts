import { describe, expect, it } from "vitest";
import {
  buildHabitItems,
  buildPalette,
  buildPrayerItems,
  buildTaskItems,
  looksLikeTask,
  type PaletteData,
} from "./paletteItems";

/**
 * What a query produces (WEB-06). The plan's acceptance test is here: "skip gym"
 * must list the three skip variants, and Enter on the first must skip today.
 */

const days = { tomorrow: "2026-12-15", endOfWeek: "2026-12-20" };

const data: PaletteData = {
  habits: [
    { id: "h_gym", name: "Gym" },
    { id: "h_quran", name: "Quran", doneToday: true },
  ],
  tasks: [{ id: "t_1", title: "Revise DBMS" }],
  prayers: [
    { id: "p_asr", label: "Asr", state: "normal" },
    { id: "p_fajr", label: "Fajr", state: "prayed" },
  ],
  days,
};

describe("skip variants", () => {
  it("lists today, until tomorrow and until end of week", () => {
    const items = buildHabitItems([{ id: "h_gym", name: "Gym" }], days);

    expect(items.map((item) => item.label)).toEqual([
      "Skip Gym today",
      "Skip Gym until tomorrow",
      "Skip Gym until end of week",
      "Log Gym",
    ]);
  });

  it("sends the day key the scope needs", () => {
    const items = buildHabitItems([{ id: "h_gym", name: "Gym" }], days);

    expect(items[0]?.action).toEqual({ kind: "skip-habit", habitId: "h_gym", scope: "today" });
    expect(items[1]?.action).toEqual({
      kind: "skip-habit",
      habitId: "h_gym",
      scope: "until",
      until: "2026-12-15",
    });
    expect(items[2]?.action).toEqual({
      kind: "skip-habit",
      habitId: "h_gym",
      scope: "until",
      until: "2026-12-20",
    });
  });

  it("does not offer to log a habit already done today", () => {
    const items = buildHabitItems([{ id: "h_quran", name: "Quran", doneToday: true }], days);
    expect(items.some((item) => item.label === "Log Quran")).toBe(false);
  });
});

describe("buildPalette", () => {
  it("finds the skip commands by name", () => {
    const { items } = buildPalette("skip gym", data);
    const labels = items.map((item) => item.label);

    expect(labels).toEqual([
      "Skip Gym today",
      "Skip Gym until tomorrow",
      "Skip Gym until end of week",
    ]);
  });

  it("offers a task-shaped query as a new task, first", () => {
    const { addTask, items } = buildPalette("2h DBMS revision before Fri", data);

    expect(addTask?.label).toBe("Add task “2h DBMS revision before Fri”");
    expect(addTask?.hint).toBe("⌘N");
    expect(addTask?.action).toEqual({ kind: "capture", text: "2h DBMS revision before Fri" });
    expect(items).toEqual([]);
  });

  it("does not offer a new task for ordinary search text", () => {
    expect(buildPalette("tasks", data).addTask).toBeNull();
    expect(buildPalette("tasks", data).items.length).toBeGreaterThan(0);
  });

  it("lists everything by default, actions first", () => {
    const { items, addTask } = buildPalette("", data);

    expect(addTask).toBeNull();
    expect(items[0]?.group).toBe("Actions");
    expect(items.some((item) => item.group === "Navigation")).toBe(true);
    expect(items.some((item) => item.label === "Go to Today")).toBe(true);
  });

  it("hides prayers already prayed", () => {
    const labels = buildPrayerItems(data.prayers).map((item) => item.label);
    expect(labels).toEqual(["Mark Asr prayed"]);
  });

  it("offers done, defer and open for a task", () => {
    const labels = buildTaskItems(data.tasks).map((item) => item.label);
    expect(labels).toEqual([
      "Mark Revise DBMS done",
      "Defer Revise DBMS to tomorrow",
      "Open Revise DBMS",
    ]);
  });
});

describe("looksLikeTask", () => {
  it("recognises a duration or a deadline", () => {
    expect(looksLikeTask("2h DBMS before fri")).toBe(true);
    expect(looksLikeTask("read 30 mins")).toBe(true);
    expect(looksLikeTask("email the landlord tomorrow")).toBe(true);
  });

  it("does not mistake a search for a task", () => {
    expect(looksLikeTask("skip gym")).toBe(false);
    expect(looksLikeTask("habits")).toBe(false);
    expect(looksLikeTask("go")).toBe(false);
  });
});
