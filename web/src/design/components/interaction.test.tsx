import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Chip, LongPress, SegmentedProgress, StreakDots, type StreakDay } from "./index";

describe("Chip", () => {
  it("is a plain span when it cannot be edited", () => {
    render(<Chip variant="prayer">Asr</Chip>);
    expect(screen.getByTestId("chip").tagName).toBe("SPAN");
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("becomes a button that advertises the editor", () => {
    render(
      <Chip variant="task" onClick={() => {}} editLabel="Edit the 45m chip">
        45m
      </Chip>,
    );

    const chip = screen.getByRole("button", { name: "Edit the 45m chip" });
    expect(chip).toHaveAttribute("aria-haspopup", "dialog");
    expect(chip).toHaveAttribute("data-variant", "task");
  });
});

describe("LongPress", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("fires after the hold, with a short buzz", () => {
    vi.useFakeTimers();
    const vibrate = vi.fn();
    vi.stubGlobal("navigator", { ...navigator, vibrate });
    const onLongPress = vi.fn();

    render(
      <LongPress onLongPress={onLongPress}>
        <span>Revision task</span>
      </LongPress>,
    );

    const target = screen.getByTestId("long-press");
    fireEvent.pointerDown(target, { clientX: 10, clientY: 10 });
    vi.advanceTimersByTime(449);
    expect(onLongPress).not.toHaveBeenCalled();

    vi.advanceTimersByTime(1);
    expect(onLongPress).toHaveBeenCalledTimes(1);
    expect(vibrate).toHaveBeenCalledWith(10);
  });

  it("cancels when the pointer travels — that was a scroll", () => {
    vi.useFakeTimers();
    const onLongPress = vi.fn();

    render(
      <LongPress onLongPress={onLongPress}>
        <span>Revision task</span>
      </LongPress>,
    );

    const target = screen.getByTestId("long-press");
    fireEvent.pointerDown(target, { clientX: 10, clientY: 10 });
    fireEvent.pointerMove(target, { clientX: 10, clientY: 40 });
    vi.advanceTimersByTime(600);

    expect(onLongPress).not.toHaveBeenCalled();
  });

  it("cancels when the finger lifts early", () => {
    vi.useFakeTimers();
    const onLongPress = vi.fn();

    render(
      <LongPress onLongPress={onLongPress}>
        <span>Revision task</span>
      </LongPress>,
    );

    const target = screen.getByTestId("long-press");
    fireEvent.pointerDown(target, { clientX: 10, clientY: 10 });
    fireEvent.pointerUp(target);
    vi.advanceTimersByTime(600);

    expect(onLongPress).not.toHaveBeenCalled();
  });

  it("maps the desktop right-click to the same action", () => {
    const onLongPress = vi.fn();

    render(
      <LongPress onLongPress={onLongPress}>
        <span>Revision task</span>
      </LongPress>,
    );

    const event = new MouseEvent("contextmenu", { bubbles: true, cancelable: true });
    fireEvent(screen.getByTestId("long-press"), event);

    expect(onLongPress).toHaveBeenCalledTimes(1);
    expect(event.defaultPrevented).toBe(true);
  });
});

describe("SegmentedProgress", () => {
  it("counts by weight, not by number of subtasks", () => {
    render(
      <SegmentedProgress
        label="Subtasks"
        segments={[
          { id: "a", weight: 40, done: true },
          { id: "b", weight: 5, done: false },
          { id: "c", weight: 5, done: false },
          { id: "d", weight: 5, done: false },
        ]}
      />,
    );

    const bar = screen.getByRole("progressbar", { name: "Subtasks" });
    // 40 of 55, not 1 of 4.
    expect(bar).toHaveAttribute("aria-valuenow", "73");
    expect(bar).toHaveAttribute("aria-valuetext", "1 of 4 subtasks done");
    expect(screen.getAllByTestId("segment")).toHaveLength(4);
    expect(screen.getAllByTestId("segment")[0]).toHaveAttribute("data-done", "true");
  });

  it("is empty, not broken, when there are no segments", () => {
    render(<SegmentedProgress label="Subtasks" segments={[]} />);
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "0");
  });
});

describe("StreakDots", () => {
  it("draws all five states and says what they mean", () => {
    const days: StreakDay[] = [
      { date: "2026-12-10", state: "full" },
      { date: "2026-12-11", state: "compressed" },
      { date: "2026-12-12", state: "skipped" },
      { date: "2026-12-13", state: "missed" },
      { date: "2026-12-14", state: "gap" },
    ];

    render(<StreakDots label="Quran reading" days={days} />);

    const dots = screen.getAllByTestId("streak-dot");
    expect(dots.map((dot) => dot.getAttribute("data-state"))).toEqual([
      "full",
      "compressed",
      "skipped",
      "missed",
      "gap",
    ]);

    const label = screen.getByTestId("streak-dots").getAttribute("aria-label") ?? "";
    expect(label).toContain("2026-12-11: done in a shorter slot");
    expect(label).toContain("2026-12-12: skipped");
    expect(label).toContain("2026-12-14: no expectation");
  });

  it("keeps a skipped day distinct from a missed one", () => {
    render(
      <StreakDots
        label="Quran reading"
        days={[
          { date: "2026-12-13", state: "skipped" },
          { date: "2026-12-14", state: "missed" },
        ]}
      />,
    );

    const dots = screen.getAllByTestId("streak-dot");
    expect(dots[0]?.className).not.toBe(dots[1]?.className);
  });
});
