import { cn } from "@/lib/cn";

/**
 * StreakDots — the last N occurrences of a habit (plan 07 §2), each in one of
 * five states. The vocabulary matters more than the dots:
 *
 * - `full`      — done, at or above the target
 * - `compressed`— done, but squeezed into a shorter slot than planned
 * - `skipped`   — the user explicitly skipped it (a decision, not a failure)
 * - `missed`    — the day passed without either
 * - `gap`       — outside the habit's window: no expectation, drawn as a hollow
 *                 dot rather than a miss, so a new habit does not open on a wall
 *                 of red
 *
 * Colour alone would not carry that distinction, so each state also differs in
 * fill and the whole row is described in words for a screen reader.
 */

export type StreakState = "full" | "compressed" | "skipped" | "missed" | "gap";

export type StreakDay = {
  /** ISO day, used as the key and in the accessible label. */
  date: string;
  state: StreakState;
};

const STATE_CLASSES: Record<StreakState, string> = {
  full: "bg-habit border-habit",
  compressed: "bg-habit/50 border-habit/50",
  skipped: "bg-transparent border-muted",
  missed: "bg-flag-bg border-flag",
  gap: "bg-transparent border-hairline",
};

const STATE_WORDS: Record<StreakState, string> = {
  full: "done",
  compressed: "done in a shorter slot",
  skipped: "skipped",
  missed: "missed",
  gap: "no expectation",
};

export type StreakDotsProps = {
  days: StreakDay[];
  label: string;
  className?: string;
};

export function StreakDots({ days, label, className }: StreakDotsProps) {
  const described = days.map((day) => `${day.date}: ${STATE_WORDS[day.state]}`).join(", ");

  return (
    <ul
      aria-label={`${label}. ${described}`}
      data-testid="streak-dots"
      className={cn("flex items-center gap-1", className)}
    >
      {days.map((day) => (
        <li
          key={day.date}
          data-testid="streak-dot"
          data-state={day.state}
          className={cn("size-2 rounded-full border", STATE_CLASSES[day.state])}
        />
      ))}
    </ul>
  );
}
