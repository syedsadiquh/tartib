/**
 * The local capture parser (WEB-14): a TS port of the deterministic backend
 * parser (`services/capture/parser.py`, CAP-1..8). Same regexes, same order —
 * duration first (combo form before single units), then priority words in the
 * settings' key order, then the deadline phrase, then the subject by keyword.
 * What it cannot decide becomes an issue, never a guess. Pure: same text and
 * context in, same draft out; no network while typing.
 */

export type CaptureSubject = {
  key: string;
  keywords: string[];
  defaultCalendar?: string | null;
  defaultCalendarId?: string | null;
  defaultEffort?: string | null;
};

export type CaptureContext = {
  /** Today as a `yyyy-mm-dd` day key in the settings timezone. */
  today: string;
  priorityWords: Record<string, string[]>;
  subjects: CaptureSubject[];
  fallbackSubject: string | null;
  defaultEffort: string | null;
  defaultSplit: string;
  slotGranularityMin: number;
  calendarsByName?: Record<string, string>;
  calendarIds?: string[];
};

export type ParsedCapture = {
  title: string;
  estMin: number | null;
  priorityKey: string | null;
  /** Deadline day key (`yyyy-mm-dd`), or null. */
  deadline: string | null;
  subjectKey: string | null;
  calendarId: string | null;
  calendarInferred: boolean;
  effortKey: string | null;
  splitKey: string;
  issues: string[];
  notes: string;
};

const COMBO = /\b(\d+(?:\.\d+)?)\s*h(?:r|rs|our|ours)?\s*(\d+)\s*m(?:in|ins|inute|inutes)?\b/i;
const HOURS_AND_MINUTES = /\b(\d+(?:\.\d+)?)\s*h(?:r|rs|our|ours)?\s+(\d{1,2})\b/i;
const HOURS = /\b(\d+(?:\.\d+)?)\s*h(?:r|rs|our|ours)?\b/i;
const MINUTES = /\b(\d+)\s*m(?:in|ins|inute|inutes)?\b/i;
const UNKNOWN_UNIT = /\b(\d+(?:\.\d+)?)\s*([a-z]+)\b/gi;
const DEADLINE =
  /\b(?:before|by|due)\s+(tomorrow|today|next week|monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun|\d{4}-\d{2}-\d{2})\b/i;
const SEPARATORS = /\s*[:|,;]+\s*/g;
const DASH_RUN = /(?:\s*[—–-]+\s*)+/g;

const NOT_A_UNIT = new Set([
  "a",
  "an",
  "and",
  "at",
  "day",
  "days",
  "for",
  "in",
  "next",
  "of",
  "on",
  "the",
  "to",
  "today",
  "tomorrow",
  "week",
  "weeks",
  "monday",
  "tuesday",
  "wednesday",
  "thursday",
  "friday",
  "saturday",
  "sunday",
  "mon",
  "tue",
  "tues",
  "wed",
  "thu",
  "thur",
  "thurs",
  "fri",
  "sat",
  "sun",
]);

const WEEKDAYS: Record<string, number> = {
  monday: 1,
  tuesday: 2,
  wednesday: 3,
  thursday: 4,
  friday: 5,
  saturday: 6,
  sunday: 7,
  mon: 1,
  tue: 2,
  tues: 2,
  wed: 3,
  thu: 4,
  thur: 4,
  thurs: 4,
  fri: 5,
  sat: 6,
  sun: 7,
};

function dayKeyToUtc(key: string): Date {
  const [y, m, d] = key.split("-").map(Number);
  return new Date(Date.UTC(y ?? 1970, (m ?? 1) - 1, d ?? 1, 12));
}

function utcToDayKey(date: Date): string {
  return date.toISOString().slice(0, 10);
}

function addDays(key: string, days: number): string {
  const date = dayKeyToUtc(key);
  date.setUTCDate(date.getUTCDate() + days);
  return utcToDayKey(date);
}

function resolveDay(when: string, today: string): string | null {
  const lowered = when.toLowerCase();
  if (lowered === "today") return today;
  if (lowered === "tomorrow") return addDays(today, 1);
  if (lowered === "next week") return addDays(today, 7);
  if (/^\d{4}-\d{2}-\d{2}$/.test(lowered)) return lowered;
  const weekday = WEEKDAYS[lowered];
  if (weekday === undefined) return null;
  const todayWeekday = ((dayKeyToUtc(today).getUTCDay() + 6) % 7) + 1;
  return addDays(today, (weekday - todayWeekday + 7) % 7);
}

function toMinutes(hours: number | null, minutes: number | null): number | null {
  let total = 0;
  if (hours != null) total += hours * 60;
  if (minutes != null) total += minutes;
  return total ? Math.round(total) : null;
}

function removeRange(text: string, start: number, end: number): string {
  return `${text.slice(0, start)} ${text.slice(end)}`;
}

function takeDuration(text: string): {
  minutes: number | null;
  rest: string;
  unknown: string | null;
} {
  const combo = COMBO.exec(text);
  if (combo)
    return {
      minutes: toMinutes(parseFloat(combo[1]!), parseInt(combo[2]!, 10)),
      rest: removeRange(text, combo.index, combo.index + combo[0].length),
      unknown: null,
    };
  const spaced = HOURS_AND_MINUTES.exec(text);
  if (spaced)
    return {
      minutes: toMinutes(parseFloat(spaced[1]!), parseInt(spaced[2]!, 10)),
      rest: removeRange(text, spaced.index, spaced.index + spaced[0].length),
      unknown: null,
    };
  const hours = HOURS.exec(text);
  if (hours)
    return {
      minutes: toMinutes(parseFloat(hours[1]!), null),
      rest: removeRange(text, hours.index, hours.index + hours[0].length),
      unknown: null,
    };
  const mins = MINUTES.exec(text);
  if (mins)
    return {
      minutes: toMinutes(null, parseInt(mins[1]!, 10)),
      rest: removeRange(text, mins.index, mins.index + mins[0].length),
      unknown: null,
    };
  for (const candidate of text.matchAll(UNKNOWN_UNIT)) {
    if (NOT_A_UNIT.has(candidate[2]!.toLowerCase())) continue;
    return {
      minutes: null,
      rest: removeRange(text, candidate.index, candidate.index + candidate[0].length),
      unknown: candidate[0],
    };
  }
  return { minutes: null, rest: text, unknown: null };
}

function takePriority(
  text: string,
  words: Record<string, string[]>,
): { key: string | null; rest: string } {
  for (const [key, vocabulary] of Object.entries(words)) {
    for (const word of vocabulary) {
      const match = new RegExp(`(?<![a-z0-9])${escapeRegExp(word)}(?![a-z0-9])`, "i").exec(text);
      if (match)
        return { key, rest: removeRange(text, match.index, match.index + match[0].length) };
    }
  }
  return { key: null, rest: text };
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function tidied(text: string): string {
  const spaced = text.replace(SEPARATORS, " ").split(/\s+/).filter(Boolean).join(" ");
  return spaced
    .replace(DASH_RUN, " — ")
    .trim()
    .replace(/^[—–-]+|[—–-]+$/g, "")
    .trim();
}

function onGrid(minutes: number | null, grid: number): number | null {
  if (minutes == null) return null;
  if (grid <= 1) return minutes;
  return Math.max(grid, Math.round(minutes / grid) * grid);
}

export function parseLine(text: string, context: CaptureContext): ParsedCapture {
  let working = text.trim();
  const issues: string[] = [];
  const notes: string[] = [];

  const duration = takeDuration(working);
  working = duration.rest;
  if (duration.unknown) {
    issues.push("unknown_unit");
    notes.push(`parsed "${duration.unknown}" as unknown unit`);
  }

  const priority = takePriority(working, context.priorityWords);
  working = priority.rest;

  let deadline: string | null = null;
  const deadlineMatch = DEADLINE.exec(working);
  if (deadlineMatch) {
    deadline = resolveDay(deadlineMatch[1]!, context.today);
    working = removeRange(
      working,
      deadlineMatch.index,
      deadlineMatch.index + deadlineMatch[0].length,
    );
  }

  let subject: CaptureSubject | null = null;
  for (const entry of context.subjects) {
    const hit = entry.keywords.some((keyword) =>
      new RegExp(`(?<![a-z0-9])${escapeRegExp(keyword.trim())}(?![a-z0-9])`, "i").test(working),
    );
    if (hit) {
      subject = entry;
      break;
    }
  }
  subject ??= context.subjects.find((s) => s.key === context.fallbackSubject) ?? null;

  let calendarId: string | null = null;
  let calendarInferred = false;
  if (
    subject?.defaultCalendarId &&
    (!context.calendarIds || context.calendarIds.includes(subject.defaultCalendarId))
  ) {
    calendarId = subject.defaultCalendarId;
    calendarInferred = true;
  } else if (subject?.defaultCalendar && context.calendarsByName) {
    const found = context.calendarsByName[subject.defaultCalendar.trim().toLowerCase()];
    if (found) {
      calendarId = found;
      calendarInferred = true;
    }
  }
  if (!calendarId) issues.push("no_calendar");

  const estMin = onGrid(duration.minutes, context.slotGranularityMin);
  if (estMin == null) issues.push("missing_estimate");

  return {
    title: tidied(working),
    estMin,
    priorityKey: priority.key,
    deadline,
    subjectKey: subject?.key ?? null,
    calendarId,
    calendarInferred,
    effortKey: subject?.defaultEffort ?? context.defaultEffort,
    splitKey: context.defaultSplit,
    issues,
    notes: notes.join("; "),
  };
}

/** The manual Estimate field: `1h30`, `1h 30m`, `90m`, `1.5h` (whole field). */
export function parseDurationText(value: string): number | null {
  const text = value.trim();
  if (!text) return null;
  // The manual field also accepts the bare combo `1h30`, which the line
  // parser's combo rule (requiring the `m`) would read as one hour.
  const bareCombo = /^(\d+(?:\.\d+)?)\s*h(?:r|rs|our|ours)?\s*(\d{1,2})$/i.exec(text);
  if (bareCombo) return toMinutes(parseFloat(bareCombo[1]!), parseInt(bareCombo[2]!, 10));
  const { minutes, rest, unknown } = takeDuration(text);
  if (unknown || tidied(rest)) return null;
  return minutes;
}

const MONTHS: Record<string, number> = {
  jan: 0,
  feb: 1,
  mar: 2,
  apr: 3,
  may: 4,
  jun: 5,
  jul: 6,
  aug: 7,
  sep: 8,
  oct: 9,
  nov: 10,
  dec: 11,
};

/**
 * The manual Deadline field: `fri`, `tomorrow`, `tomorrow 5pm`, `next week`,
 * `25 nov`, `2027-01-05`. Returns the day key plus an optional `HH:MM` time;
 * the caller combines it with the configured deadline time when absent.
 */
export function parseDeadlineField(
  value: string,
  today: string,
): { date: string; time: string } | null {
  const text = value.trim().toLowerCase();
  if (!text) return null;
  let time: string | null = null;
  let rest = text;
  const timeMatch = /\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b/.exec(text);
  // Only treat a trailing time-ish token as a time when the text has one.
  const trailing = /(?:^|\s)(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*$/.exec(text);
  if (trailing && (trailing[3] || trailing[2] || /\d{1,2}\s*(am|pm)/.test(text))) {
    let hour = parseInt(trailing[1]!, 10);
    const minute = parseInt(trailing[2] ?? "0", 10);
    if (trailing[3] === "pm" && hour < 12) hour += 12;
    if (trailing[3] === "am" && hour === 12) hour = 0;
    time = `${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}`;
    rest = text.slice(0, trailing.index).trim();
    void timeMatch;
  }
  if (/^\d{4}-\d{2}-\d{2}$/.test(rest)) return { date: rest, time: time ?? "" };
  const dayMonth = /^(\d{1,2})\s+([a-z]{3,9})$/.exec(rest);
  if (dayMonth) {
    const month = MONTHS[dayMonth[2]!.slice(0, 3)];
    if (month === undefined) return null;
    const year = Number(today.slice(0, 4));
    const candidate = `${year}-${String(month + 1).padStart(2, "0")}-${dayMonth[1]!.padStart(2, "0")}`;
    return {
      date: candidate < today ? addDays(`${year + 1}-${candidate.slice(5)}`, 0) : candidate,
      time: time ?? "",
    };
  }
  const resolved = resolveDay(rest, today);
  return resolved ? { date: resolved, time: time ?? "" } : null;
}
