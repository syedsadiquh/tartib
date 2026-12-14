import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Time, formatTime } from "./index";

/**
 * Wall-clock time is where a travelling user sees the wrong number: the same
 * instant must read as the settings zone, not as the device's. Midnight is the
 * second trap — `hour12: false` alone renders it as 24:00 in some ICU builds,
 * so the component asks for `hourCycle: "h23"` explicitly.
 */

const TZ = "Asia/Kolkata";
const instant = "2026-11-22T07:50:00Z";

describe("Time", () => {
  it("renders wall-clock time in the settings zone, not the device's", () => {
    expect(formatTime(instant, TZ)).toBe("13:20");
    expect(formatTime(instant, "UTC")).toBe("07:50");
  });

  it("renders midnight as 00:00, never 24:00", () => {
    expect(formatTime("2026-11-22T18:30:00Z", TZ)).toBe("00:00");
  });

  it("shows a placeholder for an unparseable value", () => {
    expect(formatTime("not a date", TZ)).toBe("--:--");
  });

  it("keeps the machine-readable instant on the element", () => {
    render(<Time value={instant} timeZone={TZ} />);
    const element = screen.getByTestId("time");
    expect(element).toHaveAttribute("datetime", instant);
    expect(element).toHaveTextContent("13:20");
  });

  it("names the zone when the reader may be elsewhere", () => {
    render(<Time value={instant} timeZone={TZ} withZone />);
    expect(screen.getByTestId("time")).toHaveTextContent("Asia/Kolkata");
  });
});
