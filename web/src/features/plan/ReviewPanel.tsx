"use client";

import { useMemo, useState } from "react";
import { Flag, X } from "lucide-react";
import {
  Button,
  Checkbox,
  ConfirmDialog,
  Switch,
  formatDuration,
  formatTime,
} from "@/design/components";
import {
  useApplyPlan,
  useRejectPlan,
  type PlanChange,
  type PlanRun,
} from "@/api/hooks/usePlanActions";
import { useDeferTask } from "@/api/hooks/useDeferTask";
import { readSection, usePatchSettingsSection, useSettings } from "@/api/hooks/useMe";
import { addDays, fmtDay, todayKey } from "@/lib/time";
import { cn } from "@/lib/cn";
import { dependentCount, uncheckWithDependents } from "./closure";

const KIND_LABEL: Record<PlanChange["kind"], string> = {
  create: "NEW",
  move: "MOVED",
  resize: "RESIZED",
  delete: "DELETE",
};

const KIND_CHIP: Record<PlanChange["kind"], string> = {
  create: "bg-habit-bg text-habit",
  move: "bg-primary text-on-primary",
  resize: "bg-task-bg text-task",
  delete: "bg-danger/15 text-danger",
};

/** A change's task, when the change is about one (Later date needs it). */
function taskIdOf(change: PlanChange): string | null {
  return change.ref_type === "task" ? change.ref_id : null;
}

/**
 * Review panel (WEB-20): the proposed run as a compact checklist beside the
 * ghosts it draws. Accept-all is the default; unchecking pulls dependents
 * down with it; Not now rejects single changes server-side; Later date
 * defers the task and re-plans. Apply goes through the hard confirm —
 * nothing is written to Google Calendar until it confirms.
 */
export function ReviewPanel({
  run,
  timeZone,
  overrides = {},
  onClose,
  onApplied,
}: {
  run: PlanRun;
  timeZone: string;
  overrides?: Record<string, { start: string; end: string }>;
  onClose: () => void;
  onApplied?: () => void;
}) {
  const apply = useApplyPlan();
  const reject = useRejectPlan();
  const defer = useDeferTask();
  const settings = useSettings();
  const patchSection = usePatchSettingsSection();
  const [unchecked, setUnchecked] = useState<ReadonlySet<string>>(new Set());
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  const changes = run.changes;
  const accepted = changes.filter((c) => !unchecked.has(c.id));
  const blockRules = readSection(settings.data, "block_rules");
  const autoApplySafe = blockRules.data["auto_apply_safe"] === true;

  const consequence = useMemo(() => {
    const counts = new Map<string, number>();
    for (const c of accepted)
      counts.set(KIND_LABEL[c.kind], (counts.get(KIND_LABEL[c.kind]) ?? 0) + 1);
    const parts = [...counts.entries()].map(([label, n]) => `${n} ${label.toLowerCase()}`);
    const overridden = Object.keys(overrides).length;
    return (
      `Apply ${accepted.length} change${accepted.length === 1 ? "" : "s"} (${parts.join(", ") || "none"})` +
      `${overridden ? `, ${overridden} at a time you picked` : ""} to Google Calendar. ` +
      `Changes you left unticked stay as proposals.`
    );
  }, [accepted, overrides]);

  const toggle = (change: PlanChange, checked: boolean) => {
    setError(null);
    if (checked) {
      const next = new Set(unchecked);
      next.delete(change.id);
      setUnchecked(next);
      setNote(null);
    } else {
      const pulled = dependentCount(changes, unchecked, change.id);
      setUnchecked(uncheckWithDependents(changes, unchecked, change.id));
      setNote(
        pulled > 0 ? `Also unchecks ${pulled} dependent change${pulled === 1 ? "" : "s"}.` : null,
      );
    }
  };

  const notNow = (change: PlanChange) => {
    setError(null);
    reject.mutate(
      { planRunId: run.id, changeIds: [change.id] },
      {
        onSuccess: () => setNote(`Not now — ${change.title} is suppressed for 24 hours.`),
        onError: (e) => setError(e instanceof Error ? e.message : "Could not reject that change."),
      },
    );
  };

  const later = (change: PlanChange, days: number) => {
    const taskId = taskIdOf(change);
    if (!taskId) return;
    setError(null);
    defer.mutate(
      { taskId, until: addDays(todayKey(timeZone), days) },
      {
        onSuccess: () => setNote(`${change.title} moved — a new slot is being proposed.`),
        onError: (e) => setError(e instanceof Error ? e.message : "Could not defer that task."),
      },
    );
  };

  const doApply = () => {
    setError(null);
    apply.mutate(
      { planRunId: run.id, accept: accepted.map((c) => c.id), overrides },
      {
        onSuccess: () => {
          setConfirmOpen(false);
          onApplied?.();
          onClose();
        },
        onError: (e) => {
          setConfirmOpen(false);
          setError(
            e instanceof Error && /409|stale/i.test(e.message)
              ? "The plan changed while you were reviewing — updated below. Check the ghosts again before applying."
              : e instanceof Error
                ? e.message
                : "Apply failed — nothing was changed.",
          );
        },
      },
    );
  };

  return (
    <div className="flex max-h-full flex-col" aria-label="Plan review">
      <div className="flex items-start justify-between gap-2 border-b border-hairline px-4 py-3">
        <div className="min-w-0">
          <h2 className="text-title-sm font-semibold text-ink">Re-plan</h2>
          <p className="text-label-sm text-muted tabular-nums">
            {fmtDay(new Date(run.started_at), timeZone)} {formatTime(run.started_at, timeZone)}
          </p>
          <p className="text-body-sm text-muted">Nothing is written until you accept.</p>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <span className="text-label-lg font-semibold whitespace-nowrap text-primary">
            {changes.length} change{changes.length === 1 ? "" : "s"}
          </span>
          <button
            type="button"
            aria-label="Close review"
            onClick={onClose}
            className="rounded-md p-1 text-muted hover:text-ink"
          >
            <X aria-hidden className="size-4" />
          </button>
        </div>
      </div>

      <div className="border-b border-hairline px-3 py-2">
        <Switch
          label="Auto-apply safe changes"
          description="Safe changes write to the calendar without asking."
          checked={autoApplySafe}
          onCheckedChange={(next) =>
            patchSection.mutate({
              section: "block_rules",
              data: { ...blockRules.data, auto_apply_safe: next },
              version: blockRules.version,
            })
          }
        />
      </div>

      {error ? (
        <p
          role="alert"
          className="mx-3 mt-2 rounded-card border border-danger/40 bg-danger/10 px-3 py-2 text-body-sm text-danger"
        >
          {error}
        </p>
      ) : null}
      {note ? (
        <p className="px-3 pt-2 text-body-sm text-warning" role="status">
          {note}
        </p>
      ) : null}

      <ol className="flex min-h-0 flex-1 flex-col gap-1 overflow-y-auto px-3 py-2">
        {changes.map((change) => {
          const interval = change.to_interval ?? change.from_interval;
          const isSelected = change.id === selectedId;
          return (
            <li
              key={change.id}
              data-change-id={change.id}
              className={cn(
                "rounded-card border border-hairline bg-surface-2 px-3 py-2.5",
                isSelected && "ring-2 ring-primary/50",
              )}
            >
              <div className="flex items-start gap-2">
                <Checkbox
                  checked={!unchecked.has(change.id)}
                  onCheckedChange={(checked) => toggle(change, checked === true)}
                  hideLabel
                  label={`${KIND_LABEL[change.kind]} ${change.title}`}
                />
                <button
                  type="button"
                  className="min-w-0 flex-1 text-left"
                  aria-expanded={isSelected}
                  aria-label={`Details for ${change.title}`}
                  onClick={() => setSelectedId(isSelected ? null : change.id)}
                >
                  <span className="flex items-center gap-2">
                    <span className="min-w-0 flex-1 truncate text-body-sm font-medium text-ink">
                      {change.title}
                    </span>
                    <span
                      className={cn(
                        "shrink-0 rounded-full px-2 py-0.5 text-label-sm font-semibold whitespace-nowrap",
                        KIND_CHIP[change.kind],
                      )}
                    >
                      {KIND_LABEL[change.kind]}
                    </span>
                  </span>
                  <span className="mt-0.5 block truncate text-label-sm text-muted tabular-nums">
                    {interval
                      ? `${fmtDay(interval.start, timeZone)} ${formatTime(interval.start, timeZone)}–${formatTime(interval.end, timeZone)} · ${formatDuration(Math.max(0, (new Date(interval.end).getTime() - new Date(interval.start).getTime()) / 60_000), { compact: true })}`
                      : change.reason}
                    <span
                      className={cn(
                        "font-semibold",
                        change.classification === "safe" ? "text-success" : "text-warning",
                      )}
                    >
                      {" "}
                      · {change.classification === "safe" ? "SAFE" : "ASK"}
                    </span>
                    {overrides[change.id] ? (
                      <span className="text-primary"> · will be pinned</span>
                    ) : null}
                  </span>
                  {change.why.length ? (
                    <span className="mt-0.5 block text-label-sm text-muted line-clamp-2">
                      Why: {change.why[0]}
                    </span>
                  ) : null}
                </button>
              </div>
              {isSelected ? (
                <div className="mt-1 flex flex-col gap-1 pl-7">
                  {change.why.map((why) => (
                    <p key={why} className="text-body-sm text-muted">
                      • {why}
                    </p>
                  ))}
                  {change.from_interval && change.to_interval ? (
                    <p className="text-label-sm text-muted tabular-nums">
                      From {formatTime(change.from_interval.start, timeZone)}–
                      {formatTime(change.from_interval.end, timeZone)} →{" "}
                      {formatTime(change.to_interval.start, timeZone)}–
                      {formatTime(change.to_interval.end, timeZone)}
                    </p>
                  ) : null}
                  <div className="flex flex-wrap gap-1 pt-1">
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => notNow(change)}
                      disabled={reject.isPending}
                    >
                      Not now
                    </Button>
                    {taskIdOf(change) ? (
                      <>
                        <Button size="sm" variant="ghost" onClick={() => later(change, 1)}>
                          Later: tomorrow
                        </Button>
                        <Button size="sm" variant="ghost" onClick={() => later(change, 7)}>
                          Later: next week
                        </Button>
                      </>
                    ) : null}
                  </div>
                </div>
              ) : null}
            </li>
          );
        })}
        {run.flags.length > 0 ? (
          <li className="rounded-card border border-danger/60 bg-danger/15 px-3 py-2.5 text-body-sm text-ink">
            <span className="flex items-center gap-1.5 font-semibold text-danger">
              <Flag aria-hidden className="size-3.5" />
              Flagged · {run.flags.length} flag{run.flags.length === 1 ? "" : "s"}
            </span>
            <span className="mt-1 block">
              I will not choose for you.{" "}
              <a className="font-medium text-danger underline" href="/decisions">
                Resolve
              </a>
            </span>
          </li>
        ) : null}
      </ol>

      <div className="flex items-center gap-2 border-t border-hairline px-3 py-3">
        <span className="min-w-0 flex-1 truncate text-label-sm text-muted tabular-nums">
          {accepted.length} to apply · {changes.length - accepted.length} unticked
          {run.flags.length
            ? ` · ${run.flags.length} flag${run.flags.length === 1 ? "" : "s"}`
            : ""}
        </span>
        <span className="flex shrink-0 gap-2">
          <Button
            size="sm"
            variant="secondary"
            disabled={reject.isPending}
            onClick={() =>
              reject.mutate(
                { planRunId: run.id },
                {
                  onSuccess: onClose,
                  onError: (e) => setError(e instanceof Error ? e.message : "Could not reject."),
                },
              )
            }
          >
            Reject all
          </Button>
          <Button
            size="sm"
            disabled={accepted.length === 0 || apply.isPending}
            onClick={() => setConfirmOpen(true)}
          >
            Apply {accepted.length} change{accepted.length === 1 ? "" : "s"}
          </Button>
        </span>
      </div>

      <ConfirmDialog
        open={confirmOpen}
        onOpenChange={setConfirmOpen}
        title="Apply this plan?"
        consequence={consequence}
        confirmLabel={`Apply ${accepted.length} change${accepted.length === 1 ? "" : "s"}`}
        cancelLabel="Keep reviewing"
        loading={apply.isPending}
        onConfirm={doApply}
      />
    </div>
  );
}
