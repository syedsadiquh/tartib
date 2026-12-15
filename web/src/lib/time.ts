import { TZDate } from "@date-fns/tz";
import { format, startOfWeek as startOfWeekFn } from "date-fns";

/**
 * Time in the settings timezone (WEB-04, FR-6).
 *
 * Every helper takes the zone as an argument. That is the whole design: there is
 * no module-level "current timezone", so a helper cannot silently fall back to
 * the device's zone and show 08:50 in London for a 13:20 slot in Rairangpur. The
 * app reads `settings.general.timezone` once and passes it down.
 *
 * The two formatters that already exist for rendering — `formatTime` and
 * `formatDuration` — live with their components; these are the date maths that
 * decides *which* day a thing belongs to.
 */

/** An ISO day key, `YYYY-MM-DD`, in the given zone. */
export type DayKey = string;

export function toZoned(value: string | Date | number, timeZone: string): TZDate {
  // TZDate takes an instant (ms) plus a zone; a string has to be parsed first,
  // and parsing it here rather than letting the constructor do it keeps one code
  // path for all three input shapes.
  const instant =
    typeof value === "number" ? value : value instanceof Date ? value.getTime() : Date.parse(value);
  return new TZDate(instant, timeZone);
}

/** Now, as a clock in `timeZone`. */
export function zonedNow(timeZone: string, instant: string | Date | number = Date.now()): TZDate {
  return toZoned(instant, timeZone);
}

/** The day a moment falls on, in `timeZone` — not in the device's zone. */
export function dayKey(value: string | Date | number, timeZone: string): DayKey {
  return format(toZoned(value, timeZone), "yyyy-MM-dd");
}

/** Today's key in `timeZone`. */
export function todayKey(timeZone: string, instant: string | Date | number = Date.now()): DayKey {
  return dayKey(instant, timeZone);
}

/**
 * `Sat 22` — the weekday and day number used on the week grid and the agenda.
 * No month: a week never spans more than two, and the month is in the header.
 */
export function fmtDay(value: string | Date | number, timeZone: string): string {
  return format(toZoned(value, timeZone), "EEE d");
}

/** `13:20 – 14:05`, both ends in `timeZone`. */
export function fmtRange(
  start: string | Date | number,
  end: string | Date | number,
  timeZone: string,
): string {
  const from = format(toZoned(start, timeZone), "HH:mm");
  const to = format(toZoned(end, timeZone), "HH:mm");
  return `${from} – ${to}`;
}

/** Whole minutes between two instants; negative when `end` precedes `start`. */
export function minutesBetween(start: string | Date | number, end: string | Date | number): number {
  const from = new Date(start).getTime();
  const to = new Date(end).getTime();
  if (Number.isNaN(from) || Number.isNaN(to)) return 0;
  return Math.round((to - from) / 60_000);
}

/** Whether a moment falls on today's date in `timeZone`. */
export function isToday(
  value: string | Date | number,
  timeZone: string,
  instant: string | Date | number = Date.now(),
): boolean {
  return dayKey(value, timeZone) === todayKey(timeZone, instant);
}

/**
 * The first day of the week containing `from`, in `timeZone`.
 *
 * `weekStartsOn` is required and comes from settings — Monday in this app, but a
 * number here rather than a default, because a hard-coded week start is the same
 * class of bug as a hard-coded slot length (SET-0).
 */
export function startOfWeek(
  from: string | Date | number,
  weekStartsOn: number,
  timeZone: string,
): DayKey {
  const zoned = toZoned(from, timeZone);
  return format(
    startOfWeekFn(zoned, { weekStartsOn: weekStartsOn as 0 | 1 | 2 | 3 | 4 | 5 | 6 }),
    "yyyy-MM-dd",
  );
}

/** Shift a yyyy-MM-dd day key by whole days (calendar arithmetic in the zone). */
export function addDays(key: string, days: number): DayKey {
  const zoned = toZoned(`${key}T12:00:00Z`, "UTC");
  return format(new Date(zoned.getTime() + days * 86_400_000), "yyyy-MM-dd");
}

/**
 * The ISO instant of a local midnight (00:00 in `timeZone` on `key`).
 * Server range filters require a timezone, and a UTC midnight here would
 * quietly shift the day boundary by the zone offset.
 */
export function zonedDayStartIso(key: string, timeZone: string): string {
  const naiveUtc = new Date(`${key}T00:00:00Z`);
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23",
  }).formatToParts(naiveUtc);
  const get = (t: string) => Number(parts.find((p) => p.type === t)?.value ?? 0);
  const wallAsUtc = Date.UTC(
    get("year"),
    get("month") - 1,
    get("day"),
    get("hour"),
    get("minute"),
    get("second"),
  );
  return new Date(naiveUtc.getTime() - (wallAsUtc - naiveUtc.getTime())).toISOString();
}
}
