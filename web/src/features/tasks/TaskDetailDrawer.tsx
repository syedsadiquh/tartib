"use client";

import { useState } from "react";
import {
  Button,
  Drawer,
  MarkerAI,
  MarkerAuto,
  SegmentedProgress,
  Skeleton,
  formatDuration,
  formatTime,
  type ProgressSegment,
} from "@/design/components";
import { useCalendars } from "@/api/hooks/useCapture";
import { useSettings, useTimezone } from "@/api/hooks/useMe";
import { useMovePlacement } from "@/api/hooks/usePlacementActions";
import { usePatchTask, useSetTaskState, useToggleSubtask } from "@/api/hooks/useTaskActions";
import { useTask, useTasks } from "@/api/hooks/useTasks";
import { useActivity } from "@/api/hooks/useActivity";
import { parseDurationText } from "@/features/capture/parse";
import { dayKey, fmtDay, fmtRange } from "@/lib/time";
import { cn } from "@/lib/cn";

type SubtaskRow = { id?: string; name: string; weight: string; done: boolean };

function zonedIso(date: string, time: string, timeZone: string): string {
  const naiveUtc = new Date(`${date}T${time}Z`);
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23",
  }).formatToParts(naiveUtc);
  const get = (type: string) => Number(parts.find((p) => p.type === type)?.value ?? 0);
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

/**
 * Task detail drawer (WEB-15): the in-flow right panel on `/tasks/:id` —
 * subtasks with their weights, placement strip, editable properties (save on
 * change), why-it-landed-there, what blocked it, activity history, and the
 * Pin time / Split / Skip / Done footer actions.
 */
export function TaskDetailDrawer({ taskId, onClose }: { taskId: string; onClose: () => void }) {
  const timeZone = useTimezone();
  const task = useTask(taskId);
  const activity = useActivity("task", taskId);
  const settings = useSettings();
  const calendars = useCalendars();
  const allTasks = useTasks();
  const patch = usePatchTask();
  const toggle = useToggleSubtask();
  const setState = useSetTaskState();
  const move = useMovePlacement();

  const [pinOpen, setPinOpen] = useState(false);
  const [pinValue, setPinValue] = useState("");
  const [rows, setRows] = useState<SubtaskRow[]>([]);
  const [rowsFor, setRowsFor] = useState("");

  const savePatch = (body: Parameters<typeof patch.mutate>[0]["body"]) =>
    patch.mutate({ taskId, body });

  if (task.isLoading) {
    return (
      <Drawer open onClose={onClose} title="Task">
        <Skeleton lines={6} />
      </Drawer>
    );
  }
  if (task.isError || !task.data) {
    return (
      <Drawer open onClose={onClose} title="Task">
        <p className="text-body-sm text-danger">Could not load this task.</p>
      </Drawer>
    );
  }

  const t = task.data;
  if (rowsFor !== t.id) {
    setRowsFor(t.id);
    setRows(
      t.subtasks.map((s) => ({
        id: s.id,
        name: s.name,
        weight: String(s.weight_min),
        done: s.done,
      })),
    );
  }

  const settingsData = (settings.data ?? {}) as Record<string, unknown>;
  const vocabulary = (
    Array.isArray(settingsData["vocabulary"]) ? settingsData["vocabulary"] : []
  ) as {
    kind?: string;
    key?: string;
    label?: string;
    meta?: Record<string, unknown>;
  }[];
  const vocabOfKind = (kind: string) => vocabulary.filter((v) => v.kind === kind);
  const effortEntry = vocabOfKind("effort").find((v) => v.key === t.effort_key);
  const bufferAfter = effortEntry?.meta?.["buffer_min"];
  const weightSum = rows.reduce((sum, r) => sum + (Number(r.weight) || 0), 0);
  const segments: ProgressSegment[] = t.subtasks.map((s) => ({
    id: s.id,
    weight: s.weight_min,
    done: s.done && !s.dropped,
  }));

  const fieldClass =
    "h-9 w-full rounded-control border border-hairline bg-surface-2 px-2 text-body-sm text-ink";
  const labelClass = "text-label-sm font-semibold tracking-[0.6px] text-muted uppercase";

  const saveSubtasks = () =>
    savePatch({
      subtasks: rows
        .filter((r) => r.name.trim())
        .map((r, i) => ({
          id: r.id ?? null,
          name: r.name.trim(),
          weight_min: Number(r.weight) || 0,
          done: r.done,
          dropped: false,
          sort: i,
        })),
    });

  return (
    <Drawer
      open
      onClose={onClose}
      title="Task details"
      footer={
        <>
          {t.next_block ? (
            <Button size="sm" variant="secondary" onClick={() => setPinOpen((v) => !v)}>
              Pin time
            </Button>
          ) : null}
          <Button
            size="sm"
            variant="secondary"
            onClick={() =>
              document.getElementById("task-subtasks")?.scrollIntoView({ block: "start" })
            }
          >
            Split…
          </Button>
          <Button
            size="sm"
            variant="secondary"
            onClick={() => setState.mutate({ taskId, state: "skipped" })}
          >
            Skip
          </Button>
          <Button size="sm" onClick={() => setState.mutate({ taskId, state: "done" })}>
            Done
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        <div>
          <p className="text-label-sm text-muted">
            {[t.subject_key, t.effort_key ? `Week` : null].filter(Boolean).join(" · ")}
          </p>
          <input
            aria-label="Task title"
            key={t.id}
            defaultValue={t.title}
            onBlur={(e) => {
              const value = e.target.value.trim();
              if (value && value !== t.title) savePatch({ title: value });
            }}
            className="mt-0.5 w-full bg-transparent text-title-sm font-semibold text-ink outline-none focus:ring-2 focus:ring-primary/40"
          />
          <div className="mt-1 flex flex-wrap items-center gap-1.5">
            {t.priority_key ? (
              <span className="text-label-sm text-muted">Priority {t.priority_key}</span>
            ) : null}
            {t.est_min != null ? (
              <span className="text-label-sm text-muted">
                Est {formatDuration(t.est_min, { compact: true })}
              </span>
            ) : null}
            {t.deadline ? (
              <span className="text-label-sm text-muted">Due {fmtDay(t.deadline, timeZone)}</span>
            ) : null}
            <span className="text-label-sm text-muted">{t.subtasks.length} units</span>
            <span className="text-label-sm text-muted">{t.state}</span>
            {t.is_ai ? (
              <MarkerAI tokenName={t.source || "agent"} at={t.created_at} timeZone={timeZone} />
            ) : null}
            {t.is_auto ? (
              <MarkerAuto tokenName="automatic" at={t.updated_at} timeZone={timeZone} />
            ) : null}
          </div>
          {pinOpen && t.next_block ? (
            <div className="mt-2 flex gap-2">
              <input
                aria-label="Pin time"
                type="datetime-local"
                value={pinValue}
                onChange={(e) => setPinValue(e.target.value)}
                className={fieldClass}
              />
              <Button
                size="sm"
                disabled={!pinValue}
                onClick={() => {
                  const start = new Date(pinValue);
                  const end = new Date(start.getTime() + t.next_block!.minutes * 60_000);
                  move.mutate(
                    {
                      placementId: t.next_block!.id,
                      start: start.toISOString(),
                      end: end.toISOString(),
                    },
                    { onSuccess: () => setPinOpen(false) },
                  );
                }}
              >
                Pin
              </Button>
            </div>
          ) : null}
        </div>

        <section id="task-subtasks" aria-label="Subtasks">
          <h3 className={labelClass}>Subtasks</h3>
          {segments.length ? (
            <SegmentedProgress segments={segments} label="Subtasks progress" className="mt-1" />
          ) : null}
          <ul className="mt-2 flex flex-col gap-1.5">
            {rows.map((row, i) => (
              <li key={row.id ?? i} className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={row.done}
                  onChange={() => {
                    if (row.id) toggle.mutate({ taskId, subtaskId: row.id });
                  }}
                  aria-label={`Toggle ${row.name}`}
                  className="mt-2 size-4 shrink-0 accent-[var(--primary)]"
                />
                <input
                  aria-label={`Subtask ${i + 1} name`}
                  value={row.name}
                  onChange={(e) =>
                    setRows(rows.map((r, j) => (j === i ? { ...r, name: e.target.value } : r)))
                  }
                  className={cn(fieldClass, "flex-1")}
                />
                <input
                  aria-label={`Subtask ${i + 1} weight`}
                  value={row.weight}
                  onChange={(e) =>
                    setRows(rows.map((r, j) => (j === i ? { ...r, weight: e.target.value } : r)))
                  }
                  className={cn(fieldClass, "w-16")}
                />
              </li>
            ))}
          </ul>
          <div className="mt-1 flex items-center justify-between">
            <button
              type="button"
              className="text-label-lg text-muted hover:text-ink"
              onClick={() => setRows([...rows, { name: "", weight: "", done: false }])}
            >
              + Add subtask
            </button>
            <span className="font-mono text-label-sm text-muted tabular-nums">
              weights {rows.map((r) => Number(r.weight) || 0).join(" + ") || 0} = {weightSum}
              {t.est_min != null ? ` of ${t.est_min}` : ""}
            </span>
          </div>
          <Button size="sm" variant="secondary" className="mt-1" onClick={saveSubtasks}>
            Save split
          </Button>
        </section>

        <section aria-label="Placement">
          <h3 className={labelClass}>Placement</h3>
          {t.placements.length ? (
            <ul className="mt-1 flex flex-col gap-1">
              {t.placements.map((p) => (
                <li
                  key={p.id}
                  className="flex items-center justify-between rounded-md border border-hairline bg-surface-2 px-2 py-1 text-body-sm"
                >
                  <span className="text-ink">
                    {fmtDay(p.start, timeZone)} · {fmtRange(p.start, p.end, timeZone)}
                  </span>
                  <span className="text-muted">{formatDuration(p.minutes, { compact: true })}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-1 text-body-sm text-muted">Not placed yet.</p>
          )}
        </section>

        <section aria-label="Properties" className="grid grid-cols-2 gap-2">
          <label className="flex flex-col gap-1">
            <span className={labelClass}>Effort</span>
            <select
              aria-label="Effort"
              value={t.effort_key ?? ""}
              onChange={(e) => savePatch({ effort_key: e.target.value || null })}
              className={fieldClass}
            >
              <option value="">—</option>
              {vocabOfKind("effort").map((v) => (
                <option key={v.key} value={v.key}>
                  {v.label ?? v.key}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1">
            <span className={labelClass}>Estimate</span>
            <input
              aria-label="Estimate"
              defaultValue={t.est_min != null ? formatDuration(t.est_min) : ""}
              key={`est-${t.id}-${t.est_min ?? ""}`}
              onBlur={(e) => {
                const minutes = parseDurationText(e.target.value);
                if (minutes != null && minutes !== t.est_min) savePatch({ est_min: minutes });
              }}
              className={fieldClass}
            />
          </label>
          <div className="flex flex-col gap-1">
            <span className={labelClass}>Logged</span>
            <p className="py-2 text-body-sm text-ink tabular-nums">
              {formatDuration(t.logged_min, { compact: true })}
            </p>
          </div>
          <label className="flex flex-col gap-1">
            <span className={labelClass}>Deadline</span>
            <input
              aria-label="Deadline"
              type="date"
              defaultValue={t.deadline ? dayKey(t.deadline, timeZone) : ""}
              key={`due-${t.id}-${t.deadline ?? ""}`}
              onChange={(e) =>
                savePatch({
                  deadline: e.target.value ? zonedIso(e.target.value, "23:59", timeZone) : null,
                })
              }
              className={fieldClass}
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className={labelClass}>Split</span>
            <select
              aria-label="Split"
              value={t.split_key ?? ""}
              onChange={(e) => savePatch({ split_key: e.target.value || null })}
              className={fieldClass}
            >
              <option value="">—</option>
              {vocabOfKind("split_mode").map((v) => (
                <option key={v.key} value={v.key}>
                  {v.label ?? v.key}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1">
            <span className={labelClass}>Min chunk</span>
            <input
              aria-label="Min chunk"
              type="number"
              defaultValue={t.min_chunk_min ?? ""}
              key={`min-${t.id}-${t.min_chunk_min ?? ""}`}
              onBlur={(e) =>
                savePatch({ min_chunk_min: e.target.value ? Number(e.target.value) : null })
              }
              className={fieldClass}
            />
          </label>
          <div className="flex flex-col gap-1 col-span-2">
            <span className={labelClass}>Depends on</span>
            {t.depends_on.length ? (
              <ul className="text-body-sm text-ink">
                {t.depends_on.map((dep) => {
                  const target = (allTasks.data?.items ?? []).find((x) => x.id === dep.id);
                  const done = target?.state === "done" || dep.state === "done";
                  return (
                    <li key={dep.id}>
                      {done ? "✓ " : ""}
                      {target?.title ?? dep.id}
                    </li>
                  );
                })}
              </ul>
            ) : (
              <p className="text-body-sm text-muted">Nothing</p>
            )}
          </div>
          <div className="flex flex-col gap-1">
            <span className={labelClass}>Buffer after</span>
            <p className="py-2 text-body-sm text-ink tabular-nums">
              {bufferAfter != null ? formatDuration(Number(bufferAfter), { compact: true }) : "—"}
            </p>
          </div>
          <label className="flex flex-col gap-1">
            <span className={labelClass}>Calendar</span>
            <select
              aria-label="Calendar"
              value={t.calendar_id ?? ""}
              onChange={(e) => savePatch({ calendar_id: e.target.value || null })}
              className={fieldClass}
            >
              <option value="">—</option>
              {(Array.isArray(calendars.data) ? calendars.data : []).map((c) => (
                <option key={c.id} value={c.id}>
                  {c.summary}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1">
            <span className={labelClass}>Subject</span>
            <select
              aria-label="Subject"
              value={t.subject_key ?? ""}
              onChange={(e) => savePatch({ subject_key: e.target.value || null })}
              className={fieldClass}
            >
              <option value="">—</option>
              {vocabOfKind("subject").map((v) => (
                <option key={v.key} value={v.key}>
                  {v.label ?? v.key}
                </option>
              ))}
            </select>
          </label>
        </section>

        {t.flag ? (
          <section
            aria-label="What blocked here"
            className="rounded-card border border-danger/40 bg-danger/10 p-3"
          >
            <h3 className={labelClass}>What blocked here</h3>
            <p className="mt-1 text-body-sm text-ink">{t.flag.detail}</p>
          </section>
        ) : null}

        <section aria-label="History">
          <h3 className={labelClass}>History</h3>
          {activity.isLoading ? (
            <Skeleton lines={2} className="mt-1" />
          ) : activity.data?.items.length ? (
            <ul className="mt-1 flex flex-col gap-1 text-body-sm">
              {activity.data.items.map((entry) => (
                <li key={entry.id} className="flex justify-between gap-2">
                  <span className="text-ink">{entry.summary}</span>
                  <span className="shrink-0 text-muted tabular-nums">
                    {formatTime(entry.ts, timeZone)}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-1 text-body-sm text-muted">No recorded changes yet.</p>
          )}
        </section>
      </div>
    </Drawer>
  );
}
