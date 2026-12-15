"use client";

import { useEffect, useRef, useState } from "react";
import {
  Button,
  EmptyState,
  ErrorState,
  MarkerAI,
  MarkerAuto,
  Skeleton,
  formatDuration,
  formatTime,
} from "@/design/components";
import { useDeferTask } from "@/api/hooks/useDeferTask";
import { useDeleteTask, useSetTaskState } from "@/api/hooks/useTaskActions";
import { useTasks } from "@/api/hooks/useTasks";
import { useCalendars } from "@/api/hooks/useCapture";
import { useTimezone } from "@/api/hooks/useMe";
import { fmtDay } from "@/lib/time";
import { cn } from "@/lib/cn";
import { groupTasks, isOverdue, tomorrowIso, type Task } from "./grouping";

const TABS = [
  { id: "all", label: "All" },
  { id: "inbox", label: "Inbox" },
  { id: "scheduled", label: "Scheduled" },
  { id: "overdue", label: "Overdue" },
  { id: "flagged", label: "Flagged" },
  { id: "backlog", label: "Backlog" },
  { id: "done", label: "Done" },
  { id: "by-agent", label: "By agent" },
  { id: "auto-approved", label: "Auto-approved" },
  { id: "mine", label: "Created by me" },
] as const;

type TabId = (typeof TABS)[number]["id"];

/**
 * Tasks list (WEB-13, Figma `Tartib — Tasks` 1:7863 / mobile 1:11923): tabbed,
 * searchable, grouped server data with row actions (Done ✓, Defer ⏭,
 * Backlog/Delete via the ⋯ menu) and multi-select bulk actions. The capture
 * sheet (WEB-14, next slice) wires the "+ New task" button and ⌘N; the task
 * detail drawer (WEB-15) opens from a row's Open action.
 */
export function TasksScreen() {
  const timeZone = useTimezone();
  const [tab, setTab] = useState<TabId>("all");
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const searchRef = useRef<HTMLInputElement>(null);
  const now = new Date();

  const tasks = useTasks({ tab, q: query || undefined });
  const calendars = useCalendars();
  const calendarNames = new Map(
    (Array.isArray(calendars.data) ? calendars.data : []).map((c) => [c.id, c.summary]),
  );
  const setState = useSetTaskState();
  const defer = useDeferTask();
  const remove = useDeleteTask();

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (
        e.key === "/" &&
        !(e.target instanceof HTMLInputElement) &&
        !(e.target instanceof HTMLTextAreaElement)
      ) {
        e.preventDefault();
        searchRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const toggle = (id: string) =>
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const deferTask = (id: string) => defer.mutate({ taskId: id, until: tomorrowIso(now) });
  const openCapture = () => window.dispatchEvent(new CustomEvent("tartib:capture"));

  if (tasks.isLoading) return <Skeleton lines={8} className="p-4" />;
  if (tasks.isError || !tasks.data) {
    return (
      <ErrorState
        title="Tasks didn't load"
        message="The task list couldn't be read from the API. Nothing was changed — this is only the read failing."
        onRetry={() => void tasks.refetch()}
      />
    );
  }

  const counts = tasks.data.counts;
  const items = tasks.data.items;
  const sections =
    tab === "all" ? groupTasks(items, now) : items.length ? [{ title: "", tasks: items }] : [];
  const countFor = (id: TabId): number | undefined =>
    id === "all"
      ? counts.all
      : id === "inbox"
        ? counts.inbox
        : id === "scheduled"
          ? counts.scheduled
          : id === "overdue"
            ? counts.overdue
            : id === "backlog"
              ? counts.backlog
              : id === "done"
                ? counts.done
                : id === "by-agent"
                  ? counts.by_agent
                  : id === "auto-approved"
                    ? counts.auto_approved
                    : undefined;

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-3 px-4 py-4 md:px-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-body-sm text-muted">
          Tasks · {counts.inbox} in inbox · {counts.scheduled} scheduled · {counts.overdue} overdue
          · {counts.backlog} in backlog
        </p>
        <div className="flex gap-2">
          <Button size="sm" onClick={openCapture}>
            + New task
          </Button>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <input
          ref={searchRef}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search tasks ( / )"
          aria-label="Search tasks"
          className="h-9 w-56 rounded-control border border-hairline bg-surface-1 px-3 text-body-sm text-ink"
        />
        <div role="tablist" aria-label="Task filters" className="flex flex-wrap gap-1">
          {TABS.map((t) => {
            const count = countFor(t.id);
            return (
              <button
                key={t.id}
                role="tab"
                aria-selected={tab === t.id}
                onClick={() => setTab(t.id)}
                className={cn(
                  "rounded-full px-2.5 py-1 text-label-md font-medium",
                  tab === t.id
                    ? "bg-primary text-on-primary"
                    : "bg-surface-2 text-muted hover:text-ink",
                )}
              >
                {t.label}
                {count !== undefined ? ` · ${count}` : ""}
              </button>
            );
          })}
        </div>
      </div>

      {selected.size ? (
        <div className="flex flex-wrap items-center gap-2 rounded-card border border-hairline bg-surface-1 px-3 py-2">
          <span className="text-body-sm text-ink">{selected.size} selected</span>
          <Button
            size="sm"
            variant="secondary"
            onClick={() =>
              selected.forEach((id) => setState.mutate({ taskId: id, state: "backlog" }))
            }
          >
            Move to backlog
          </Button>
          <Button size="sm" variant="secondary" onClick={() => selected.forEach(deferTask)}>
            Defer to tomorrow
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setSelected(new Set())}>
            Clear
          </Button>
        </div>
      ) : null}

      {items.length === 0 ? (
        <EmptyState
          title="No tasks here"
          body="Nothing matches this filter. Capture something new or pick another tab."
        />
      ) : (
        sections.map((section) => (
          <section
            key={section.title || tab}
            aria-label={section.title || "Tasks"}
            className="flex flex-col gap-1"
          >
            {section.title ? (
              <h2 className="text-label-sm font-semibold tracking-[0.6px] text-muted uppercase">
                {section.title}
              </h2>
            ) : null}
            <div className="hidden overflow-x-auto md:block">
              <table className="w-full min-w-[860px] text-body-sm">
                <thead>
                  <tr className="border-b border-hairline text-left text-label-sm text-muted">
                    <th className="w-8 py-1">
                      <span className="sr-only">Select</span>
                    </th>
                    <th className="py-1">Task</th>
                    <th>Subject</th>
                    <th>Est</th>
                    <th>Priority</th>
                    <th>Calendar</th>
                    <th>Deadline</th>
                    <th>Split</th>
                    <th>Last change</th>
                    <th>
                      <span className="sr-only">Actions</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {section.tasks.map((task) => (
                    <TaskRow
                      key={task.id}
                      task={task}
                      calendarName={
                        task.calendar_id ? calendarNames.get(task.calendar_id) : undefined
                      }
                      now={now}
                      timeZone={timeZone}
                      selected={selected.has(task.id)}
                      onToggle={() => toggle(task.id)}
                      onDone={() => setState.mutate({ taskId: task.id, state: "done" })}
                      onDefer={() => deferTask(task.id)}
                      onBacklog={() => setState.mutate({ taskId: task.id, state: "backlog" })}
                      onDelete={() => remove.mutate({ taskId: task.id })}
                    />
                  ))}
                </tbody>
              </table>
            </div>
            <ul className="flex flex-col gap-1 md:hidden">
              {section.tasks.map((task) => (
                <MobileTaskCard
                  key={task.id}
                  task={task}
                  now={now}
                  timeZone={timeZone}
                  selected={selected.has(task.id)}
                  onToggle={() => toggle(task.id)}
                  onDone={() => setState.mutate({ taskId: task.id, state: "done" })}
                  onBacklog={() => setState.mutate({ taskId: task.id, state: "backlog" })}
                  onDefer={() => deferTask(task.id)}
                />
              ))}
            </ul>
          </section>
        ))
      )}
    </div>
  );
}

function deadlineClass(task: Task, now: Date): string {
  if (!task.deadline) return "text-muted";
  if (isOverdue(task, now)) return "font-semibold text-danger";
  const withinDay = new Date(task.deadline).getTime() - now.getTime() < 24 * 3_600_000;
  return withinDay ? "text-warning" : "text-muted";
}

function TaskRow({
  task,
  calendarName,
  now,
  timeZone,
  selected,
  onToggle,
  onDone,
  onDefer,
  onBacklog,
  onDelete,
}: {
  task: Task;
  calendarName?: string;
  now: Date;
  timeZone: string;
  selected: boolean;
  onToggle: () => void;
  onDone: () => void;
  onDefer: () => void;
  onBacklog: () => void;
  onDelete: () => void;
}) {
  const secondLine = [
    task.gates.length ? task.gates.join(" · ") : null,
    task.depends_on.length
      ? `depends on ${task.depends_on.length} task${task.depends_on.length === 1 ? "" : "s"}`
      : null,
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <tr className="border-b border-hairline align-top">
      <td className="py-2">
        <input
          type="checkbox"
          checked={selected}
          onChange={onToggle}
          aria-label={`Select ${task.title}`}
        />
      </td>
      <td className="py-2 pr-2">
        <span className="flex items-center gap-1.5 font-medium text-ink">
          <a href={`/tasks/${task.id}`} className="hover:underline">
            {task.title}
          </a>
          {task.is_ai ? (
            <MarkerAI tokenName={task.source || "agent"} at={task.created_at} timeZone={timeZone} />
          ) : null}
          {task.is_auto ? (
            <MarkerAuto tokenName="automatic" at={task.updated_at} timeZone={timeZone} />
          ) : null}
        </span>
        {secondLine ? <span className="block text-label-sm text-muted">{secondLine}</span> : null}
      </td>
      <td className="text-muted">{task.subject_key ?? "—"}</td>
      <td className="tabular-nums">
        {task.est_min != null ? formatDuration(task.est_min, { compact: true }) : "—"}
      </td>
      <td>{task.priority_key ?? "—"}</td>
      <td className="max-w-44 truncate text-muted" title={task.calendar_id ?? undefined}>
        {calendarName ?? (task.calendar_id ? `${task.calendar_id.slice(0, 8)}…` : "—")}
        {task.calendar_inferred ? " (auto)" : ""}
      </td>
      <td className={cn("tabular-nums", deadlineClass(task, now))}>
        {task.deadline ? fmtDay(task.deadline, timeZone) : "—"}
      </td>
      <td className="text-muted">{task.split_key}</td>
      <td className="text-muted tabular-nums">{formatTime(task.updated_at, timeZone)}</td>
      <td className="whitespace-nowrap">
        <Button size="sm" variant="ghost" onClick={onDone} aria-label={`Done ${task.title}`}>
          Done ✓
        </Button>
        <Button size="sm" variant="ghost" onClick={onDefer} aria-label={`Defer ${task.title}`}>
          Defer ⏭
        </Button>
        <Button size="sm" variant="ghost" onClick={onBacklog} aria-label={`Backlog ${task.title}`}>
          Backlog
        </Button>
        <Button size="sm" variant="ghost" onClick={onDelete} aria-label={`Delete ${task.title}`}>
          Delete
        </Button>
      </td>
    </tr>
  );
}

function MobileTaskCard({
  task,
  now,
  timeZone,
  selected,
  onToggle,
  onDone,
  onBacklog,
  onDefer,
}: {
  task: Task;
  now: Date;
  timeZone: string;
  selected: boolean;
  onToggle: () => void;
  onDone: () => void;
  onBacklog: () => void;
  onDefer: () => void;
}) {
  const startX = useRef<number | null>(null);
  return (
    <li
      data-testid={`task-card-${task.id}`}
      className="rounded-card border border-hairline bg-surface-1 px-3 py-2"
      onTouchStart={(e) => {
        startX.current = e.touches[0]?.clientX ?? null;
      }}
      onTouchEnd={(e) => {
        const endX = e.changedTouches[0]?.clientX ?? null;
        if (startX.current != null && endX != null && startX.current - endX > 60) onBacklog();
        startX.current = null;
      }}
    >
      <div className="flex items-start gap-2">
        <input
          type="checkbox"
          checked={selected}
          onChange={onToggle}
          aria-label={`Select ${task.title}`}
          className="mt-1"
        />
        <div className="min-w-0 flex-1">
          <p className="flex items-center gap-1.5 truncate text-body-sm font-medium text-ink">
            {task.title}
            {task.is_ai ? (
              <MarkerAI
                tokenName={task.source || "agent"}
                at={task.created_at}
                timeZone={timeZone}
              />
            ) : null}
          </p>
          <p className="text-label-sm text-muted">
            {task.est_min != null ? formatDuration(task.est_min, { compact: true }) : "no est"} ·{" "}
            {task.state}
            {task.priority_key ? ` · ${task.priority_key}` : ""}
          </p>
          {task.gates.length ? (
            <p className="text-label-sm text-danger">{task.gates.join(" · ")}</p>
          ) : null}
          {task.deadline ? (
            <p className={cn("text-label-sm tabular-nums", deadlineClass(task, now))}>
              {fmtDay(task.deadline, timeZone)}
            </p>
          ) : null}
        </div>
      </div>
      <div className="mt-1 flex gap-1">
        <Button size="sm" variant="secondary" onClick={onDone}>
          Done
        </Button>
        <Button size="sm" variant="ghost" onClick={onDefer}>
          Defer
        </Button>
        <Button size="sm" variant="ghost" onClick={onBacklog}>
          Backlog
        </Button>
      </div>
    </li>
  );
}
