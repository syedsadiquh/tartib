import { describe, expect, it } from "vitest";
import {
  dayKey,
  fmtDay,
  fmtRange,
  isToday,
  minutesBetween,
  startOfWeek,
  todayKey,
  toZoned,
  zonedNow,
} from "./time";

/**
 * FR-6: every date in this app is read in the settings timezone, whatever the
 * device says. These cases are written with instants whose UTC date differs from
 * their date in Asia/Kolkata — a helper that quietly used the device zone would
 * pass a naive test and fail every one of these.
 */

const IST = "Asia/Kolkata"; // UTC+05:30, no DST
const LONDON = "Europe/London";

describe("time in the settings zone", () => {
  it("puts a late-evening IST moment on the right day, not the UTC day", () => {
    // 2026-12-14T20:00Z is already 2026-12-15 01:30 in Kolkata.
    const instant = "2026-12-14T20:00:00Z";
    expect(dayKey(instant, IST)).toBe("2026-12-15");
    expect(dayKey(instant, "UTC")).toBe("2026-12-14");
  });

  it("puts an early-morning IST moment on the right day", () => {
    // 2026-12-14T00:30Z is 06:00 on the 14th in Kolkata but 00:30 in UTC —
    // the case a device-zone helper gets right by luck and a UTC one by accident.
    const instant = "2026-12-14T00:30:00Z";
    expect(dayKey(instant, IST)).toBe("2026-12-14");
    expect(fmtRange(instant, "2026-12-14T01:00:00Z", IST)).toBe("06:00 – 06:30");
  });

  it("names the weekday and day number in the settings zone", () => {
    // 2026-12-13T20:00Z is Sunday evening in UTC and 01:30 on Monday in Kolkata.
    expect(fmtDay("2026-12-13T20:00:00Z", IST)).toBe("Mon 14");
    expect(fmtDay("2026-12-13T20:00:00Z", "UTC")).toBe("Sun 13");
  });

  it("answers 'is this today' against the zone, not the device", () => {
    const now = "2026-12-14T20:00:00Z"; // 01:30 on the 15th in IST
    expect(isToday("2026-12-15T01:00:00Z", IST, now)).toBe(true);
    expect(isToday("2026-12-14T12:00:00Z", IST, now)).toBe(false);
  });

  it("gives today's key from the same instant in two zones", () => {
    const instant = "2026-12-14T20:00:00Z";
    expect(todayKey(IST, instant)).toBe("2026-12-15");
    expect(todayKey(LONDON, instant)).toBe("2026-12-14");
  });

  it("handles a zone that is behind UTC", () => {
    // 03:00Z is 22:00 the previous day in New York.
    expect(dayKey("2026-12-14T03:00:00Z", "America/New_York")).toBe("2026-12-13");
    expect(fmtRange("2026-12-14T03:00:00Z", "2026-12-14T04:00:00Z", "America/New_York")).toBe(
      "22:00 – 23:00",
    );
  });
});

describe("week start", () => {
  it("snaps to Monday when settings say Monday", () => {
    // 2026-12-17 is a Thursday.
    expect(startOfWeek("2026-12-17T10:00:00Z", 1, IST)).toBe("2026-12-14");
  });

  it("snaps to Sunday when settings say Sunday", () => {
    expect(startOfWeek("2026-12-17T10:00:00Z", 0, IST)).toBe("2026-12-13");
  });

  it("is idempotent — a week start is its own week start", () => {
    expect(startOfWeek("2026-12-14T00:00:00Z", 1, IST)).toBe(
      startOfWeek(startOfWeek("2026-12-17T10:00:00Z", 1, IST), 1, IST),
    );
  });

  it("uses the settings zone when the UTC date is a different weekday", () => {
    // 2026-12-20T20:00Z is already Monday the 21st in Kolkata.
    expect(dayKey("2026-12-20T20:00:00Z", IST)).toBe("2026-12-21");
    expect(startOfWeek("2026-12-20T20:00:00Z", 1, IST)).toBe("2026-12-21");
    expect(startOfWeek("2026-12-20T20:00:00Z", 1, "UTC")).toBe("2026-12-14");
  });
});

describe("durations", () => {
  it("counts whole minutes between two instants", () => {
    expect(minutesBetween("2026-12-14T13:20:00Z", "2026-12-14T15:05:00Z")).toBe(105);
  });

  it("goes negative when the end precedes the start", () => {
    expect(minutesBetween("2026-12-14T15:05:00Z", "2026-12-14T13:20:00Z")).toBe(-105);
  });

  it("survives rubbish rather than returning NaN", () => {
    expect(minutesBetween("not a date", "2026-12-14T13:20:00Z")).toBe(0);
  });

  it("does not care about the zone — an instant is an instant", () => {
    expect(minutesBetween("2026-12-14T13:20:00Z", "2026-12-14T15:05:00Z")).toBe(
      minutesBetween("2026-12-14T18:50:00+05:30", "2026-12-14T20:35:00+05:30"),
    );
  });
});

describe("zone objects", () => {
  it("carries the zone on the date it returns", () => {
    const zoned = toZoned("2026-12-14T20:00:00Z", IST);
    expect(zoned.timeZone).toBe(IST);
    expect(zoned.getHours()).toBe(1);
    expect(zoned.getDate()).toBe(15);
  });

  it("builds now in the given zone from an explicit instant", () => {
    const now = zonedNow(IST, "2026-12-14T20:00:00Z");
    expect(now.timeZone).toBe(IST);
    expect(now.getMinutes()).toBe(30);
  });
});
