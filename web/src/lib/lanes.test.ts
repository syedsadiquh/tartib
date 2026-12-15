import { describe, expect, it } from "vitest";
import { assignLanes, laneStyle } from "./lanes";

/**
 * Overlapping blocks must sit side by side, the way every calendar draws them.
 * The failure this guards against: every block at `inset-x-0` and the later
 * one painted on top of the earlier, so a clash simply hides a commitment.
 */

const mins = (s: string) => {
  const [h, m] = s.split(":").map(Number) as [number, number];
  return h * 60 + m;
};
const block = (start: string, end: string) => ({ start: mins(start), end: mins(end) });

describe("assignLanes", () => {
  it("leaves non-overlapping blocks full width", () => {
    expect(assignLanes([block("09:00", "10:00"), block("11:00", "12:00")])).toEqual([
      { lane: 0, lanes: 1 },
      { lane: 0, lanes: 1 },
    ]);
  });

  it("puts two overlapping blocks side by side", () => {
    expect(assignLanes([block("09:00", "10:30"), block("09:30", "11:00")])).toEqual([
      { lane: 0, lanes: 2 },
      { lane: 1, lanes: 2 },
    ]);
  });

  it("reuses a lane once the earlier block has ended", () => {
    // A 09:00–09:30, B 09:15–10:00, C 09:45–10:15: A and C never touch, so C
    // takes A's lane and the cluster needs only two lanes, not three.
    const lanes = assignLanes([
      block("09:00", "09:30"),
      block("09:15", "10:00"),
      block("09:45", "10:15"),
    ]);
    expect(lanes.map((l) => l.lanes)).toEqual([2, 2, 2]);
    expect(lanes.map((l) => l.lane)).toEqual([0, 1, 0]);
  });

  it("sizes each cluster independently", () => {
    const lanes = assignLanes([
      block("09:00", "10:00"),
      block("09:30", "10:30"), // cluster of two
      block("14:00", "15:00"), // alone again
    ]);
    expect(lanes).toEqual([
      { lane: 0, lanes: 2 },
      { lane: 1, lanes: 2 },
      { lane: 0, lanes: 1 },
    ]);
  });

  it("handles a fully overlapping stack", () => {
    const lanes = assignLanes([
      block("10:00", "11:00"),
      block("10:00", "11:00"),
      block("10:00", "11:00"),
    ]);
    expect(lanes.map((l) => l.lane)).toEqual([0, 1, 2]);
    expect(lanes.every((l) => l.lanes === 3)).toBe(true);
  });

  it("splits the column width by lane count", () => {
    expect(laneStyle({ lane: 0, lanes: 2 })).toEqual({
      left: "calc(0% + 0px)",
      width: "calc(50% - 0px)",
    });
    expect(laneStyle({ lane: 1, lanes: 2 })).toEqual({
      left: "calc(50% + 0px)",
      width: "calc(50% - 0px)",
    });
  });
});
