import { cn } from "@/lib/cn";

/**
 * SegmentedProgress — the subtask bar (TSK-8, plan 07 §2): one segment per
 * subtask, each width proportional to its weight, filled when done.
 *
 * Weight is what makes this honest. A task with one 40-minute subtask and three
 * 5-minute ones is not 25% done when the first is ticked; the bar shows 40/55.
 * The accessible value is the same fraction, not the segment count, so a screen
 * reader hears the same thing the bar draws.
 */

export type ProgressSegment = {
  id: string;
  /** Relative weight; must be > 0. */
  weight: number;
  done: boolean;
};

export type SegmentedProgressProps = {
  segments: ProgressSegment[];
  /** Names the whole bar for assistive tech, e.g. "Subtasks". */
  label: string;
  className?: string;
};

export function SegmentedProgress({ segments, label, className }: SegmentedProgressProps) {
  const total = segments.reduce((sum, segment) => sum + Math.max(0, segment.weight), 0);
  const done = segments.reduce(
    (sum, segment) => (segment.done ? sum + Math.max(0, segment.weight) : sum),
    0,
  );
  const percent = total === 0 ? 0 : Math.round((done / total) * 100);
  const doneCount = segments.filter((segment) => segment.done).length;

  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={percent}
      aria-valuetext={`${doneCount} of ${segments.length} subtasks done`}
      data-testid="segmented-progress"
      data-percent={percent}
      className={cn("flex h-1.5 w-full gap-0.5 overflow-hidden rounded-full", className)}
    >
      {segments.map((segment) => (
        <span
          key={segment.id}
          data-testid="segment"
          data-done={segment.done ? "true" : "false"}
          style={{ flexGrow: Math.max(0, segment.weight) }}
          className={cn(
            "h-full rounded-full transition-colors duration-[var(--dur-state)]",
            segment.done ? "bg-primary" : "bg-surface-3",
          )}
        />
      ))}
    </div>
  );
}
