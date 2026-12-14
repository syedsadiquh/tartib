import { describe, expect, it } from "vitest";
import { parseDeadlineField, parseDurationText, parseLine, type CaptureContext } from "./parse";
import fixture from "./__fixtures__/parser_cases.json";

const context: CaptureContext = {
  today: fixture.today,
  priorityWords: {
    high: ["high", "urgent", "p1", "!!"],
    medium: ["med", "medium", "p2"],
    low: ["low", "p3"],
  },
  subjects: [
    {
      key: "cybersec",
      keywords: ["cyber", "cybersec", "recon", "enumeration", "portswigger", "burp"],
      defaultCalendar: "Learnings",
      defaultEffort: "high",
    },
    { key: "arabic", keywords: ["arabic"], defaultCalendar: "Arabic" },
    { key: "personal", keywords: ["call", "family", "home"], defaultCalendar: "Family" },
  ],
  fallbackSubject: null,
  defaultEffort: "medium",
  defaultSplit: "none",
  slotGranularityMin: 5,
  calendarsByName: { learnings: "cal-learnings", arabic: "cal-arabic", family: "cal-family" },
  calendarIds: ["cal-learnings", "cal-arabic", "cal-family"],
};

function addDays(key: string, days: number): string {
  const date = new Date(`${key}T12:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

describe("capture parser parity with the backend table", () => {
  for (const testCase of fixture.cases) {
    it(testCase.text, () => {
      const parsed = parseLine(testCase.text, context);
      const expected = testCase.expect as Record<string, unknown>;
      if ("estMin" in expected) expect(parsed.estMin).toBe(expected.estMin);
      if ("title" in expected) expect(parsed.title).toBe(expected.title);
      if ("priorityKey" in expected) expect(parsed.priorityKey).toBe(expected.priorityKey);
      if ("subjectKey" in expected) expect(parsed.subjectKey).toBe(expected.subjectKey);
      if ("calendarId" in expected) expect(parsed.calendarId).toBe(expected.calendarId);
      if ("calendarInferred" in expected)
        expect(parsed.calendarInferred).toBe(expected.calendarInferred);
      if ("deadlineOffsetDays" in expected) {
        expect(parsed.deadline).toBe(addDays(fixture.today, expected.deadlineOffsetDays as number));
      }
      if ("issues" in expected) expect(parsed.issues).toEqual(expected.issues);
    });
  }
});

describe("manual field parsers", () => {
  it("parses estimate field forms", () => {
    expect(parseDurationText("1h30")).toBe(90);
    expect(parseDurationText("1h 30m")).toBe(90);
    expect(parseDurationText("90m")).toBe(90);
    expect(parseDurationText("1.5h")).toBe(90);
    expect(parseDurationText("an hour")).toBeNull();
  });

  it("parses deadline field forms", () => {
    expect(parseDeadlineField("fri", fixture.today)).toEqual({ date: "2026-12-18", time: "" });
    expect(parseDeadlineField("tomorrow", fixture.today)).toEqual({ date: "2026-12-15", time: "" });
    expect(parseDeadlineField("tomorrow 5pm", fixture.today)).toEqual({
      date: "2026-12-15",
      time: "17:00",
    });
    expect(parseDeadlineField("next week", fixture.today)).toEqual({
      date: "2026-12-21",
      time: "",
    });
    expect(parseDeadlineField("25 nov", fixture.today)).toEqual({ date: "2027-11-25", time: "" });
    expect(parseDeadlineField("2027-01-05", fixture.today)).toEqual({
      date: "2027-01-05",
      time: "",
    });
    expect(parseDeadlineField("whenever", fixture.today)).toBeNull();
  });
});
