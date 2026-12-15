"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  Button,
  Card,
  EmptyState,
  ErrorState,
  MarkerAI,
  Skeleton,
  formatDuration,
} from "@/design/components";
import { useDeferTask } from "@/api/hooks/useDeferTask";
import { useSetTaskState } from "@/api/hooks/useTaskActions";
import { useTasks } from "@/api/hooks/useTasks";
import { useTimezone } from "@/api/hooks/useMe";
import { fmtDay } from "@/lib/time";
import { cn } from "@/lib/cn";
import { ShellHeaderSubtitle } from "@/shell/ShellSlots";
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
  const setState = useSetTaskState();
  const defer = useDeferTask();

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
    <div className="flex w-full flex-col gap-4 pb-4">
      <Card className="p-4">
        <div className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center gap-2">
            <ShellHeaderSubtitle>
              {counts.inbox} inbox · {counts.scheduled} scheduled · {counts.overdue} overdue ·{" "}
              {counts.backlog} backlog
            </ShellHeaderSubtitle>
            <div className="ml-auto flex items-center gap-2">
              <input
                ref={searchRef}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search tasks…"
                aria-label="Search tasks"
                className="h-9 w-52 rounded-control border border-hairline bg-surface-2 px-3 text-body-sm text-ink"
              />
              <Button size="sm" onClick={openCapture}>
                + New task
              </Button>
            </div>
          </div>

          <div
            role="tablist"
            aria-label="Task filters"
            className="flex max-w-full flex-nowrap items-center gap-0.5 overflow-x-auto rounded-full border border-hairline bg-surface-2 p-1"
          >
            {TABS.map((t) => {
              const count = countFor(t.id);
              return (
                <button
                  key={t.id}
                  role="tab"
                  aria-selected={tab === t.id}
                  onClick={() => setTab(t.id)}
                  className={cn(
                    "rounded-full px-3 py-1.5 text-label-lg font-medium whitespace-nowrap transition-colors",
                    tab === t.id
                      ? "bg-surface-3 text-ink"
                      : t.id === "overdue"
                        ? "text-danger hover:text-danger"
                        : "text-muted hover:text-ink",
                  )}
                >
                  {t.label}
                  {count !== undefined ? (
                    <span className="ml-1 text-label-sm opacity-70 tabular-nums">{count}</span>
                  ) : null}
                </button>
              );
            })}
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
            <>
              {/* One table for every group: a table per group recomputes its
                  column widths from its own rows, so the headings and the rows
                  of the second group no longer line up. */}
              <div className="hidden overflow-x-auto md:block">
                <table className="w-full min-w-[640px] text-body-sm">
                  <thead>
                    <tr className="text-left text-label-sm text-muted">
                      <th className="w-8 pb-1">
                        <span className="sr-only">Select</span>
                      </th>
                      <th className="pb-1 font-semibold tracking-[0.55px] uppercase">Task</th>
                      <th className="w-40 pb-1 font-semibold tracking-[0.55px] uppercase">
                        Subject
                      </th>
                      <th className="w-20 pb-1 font-semibold tracking-[0.55px] uppercase">Est</th>
                      <th className="w-24 pb-1 font-semibold tracking-[0.55px] uppercase">
                        Priority
                      </th>
                    </tr>
                  </thead>
                  {sections.map((section) => (
                    <tbody key={section.title || tab}>
                      {section.title ? (
                        <tr>
                          <td
                            colSpan={5}
                            className={cn(
                              "pt-4 pb-1 text-label-sm font-semibold tracking-[0.6px] uppercase",
                              section.title.startsWith("OVERDUE") ? "text-danger" : "text-muted",
                            )}
                          >
                            {section.title}
                            <span className="ml-2 tabular-nums opacity-70">
                              · {section.tasks.length}
                            </span>
                          </td>
                        </tr>
                      ) : null}
                      {section.tasks.map((task) => (
                        <TaskRow
                          key={task.id}
                          task={task}
                          selected={selected.has(task.id)}
                          onToggle={() => toggle(task.id)}
                        />
                      ))}
                    </tbody>
                  ))}
                </table>
              </div>

              <div className="flex flex-col gap-5 md:hidden">
                {sections.map((section) => (
                  <section
                    key={section.title || tab}
                    aria-label={section.title || "Tasks"}
                    className="flex flex-col gap-1"
                  >
                    {section.title ? (
                      <h2
                        className={cn(
                          "flex items-baseline gap-2 text-label-sm font-semibold tracking-[0.6px] uppercase",
                          section.title.startsWith("OVERDUE") ? "text-danger" : "text-muted",
                        )}
                      >
                        {section.title}
                        <span className="tabular-nums opacity-70">· {section.tasks.length}</span>
                      </h2>
                    ) : null}
                    <ul className="flex flex-col gap-1">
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
                ))}
              </div>
            </>
          )}
        </div>
      </Card>
    </div>
  );
}

function deadlineClass(task: Task, now: Date): string {
  if (!task.deadline) return "text-muted";
  if (isOverdue(task, now)) return "font-semibold text-danger";
  const withinDay = new Date(task.deadline).getTime() - now.getTime() < 24 * 3_600_000;
  return withinDay ? "text-warning" : "text-muted";
}

/** Gate codes arrive snake_case from the API (`missing_calendar`); the frame
 *  shows the human sentence, amber when the task needs input. */
const GATE_LABELS: Record<string, string> = {
  missing_calendar: "Needs calendar",
  missing_priority: "Needs priority",
  missing_estimate: "Needs estimate",
  missing_est: "Needs estimate",
  needs_calendar: "Needs calendar",
  needs_priority: "Needs priority",
  needs_estimate: "Needs estimate",
  needs_est: "Needs estimate",
};

function humanGate(gate: string): string {
  return (
    GATE_LABELS[gate] ??
    gate
      .replace(/^(missing|needs)_/, "Needs ")
      .replace(/_/g, " ")
      .replace(/^./, (c) => c.toUpperCase())
  );
}

function isNeedsGate(gate: string): boolean {
  return gate.startsWith("missing_") || gate.startsWith("needs_");
}

function TaskRow({
  task,
  selected,
  onToggle,
}: {
  task: Task;
  selected: boolean;
  onToggle: () => void;
}) {
  const needsInput = task.gates.some(isNeedsGate);
  const secondLine = [
    task.gates.length ? task.gates.map(humanGate).join(" · ") : null,
    task.depends_on.length
      ? `depends on ${task.depends_on.length} task${task.depends_on.length === 1 ? "" : "s"}`
      : null,
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <tr className={cn("align-top", selected && "[&>td]:bg-accent-soft")}>
      <td className="rounded-l-card py-3 pl-3">
        <input
          type="checkbox"
          checked={selected}
          onChange={onToggle}
          aria-label={`Select ${task.title}`}
        />
      </td>
      <td className="py-3 pr-2">
        <a
          href={`/tasks/${task.id}`}
          className="text-title-sm font-semibold text-ink hover:underline"
        >
          {task.title}
        </a>
        {secondLine ? (
          <span className={cn("block text-label-sm", needsInput ? "text-warning" : "text-muted")}>
            {secondLine}
          </span>
        ) : null}
      </td>
      <td className="py-3 text-body-md text-muted">{task.subject_key ?? "—"}</td>
      <td className="py-3 font-mono text-mono-md tabular-nums">
        {task.est_min != null ? formatDuration(task.est_min, { compact: true }) : "—"}
      </td>
      <td className="rounded-r-card py-3 pr-3">{priorityCell(task.priority_key)}</td>
    </tr>
  );
}

function priorityCell(key: string | null): ReactNode {
  if (!key) return <span className="text-faint">—</span>;
  const lower = key.toLowerCase();
  const label = key.charAt(0).toUpperCase() + key.slice(1);
  if (lower.includes("high") || lower === "p1" || lower === "urgent") {
    return <span className="font-semibold text-danger">{label}</span>;
  }
  if (lower.includes("medium") || lower === "p2" || lower === "normal") {
    return <span className="text-ink">{label}</span>;
  }
  if (lower.includes("low")) return <span className="text-muted">{label}</span>;
  return <span className="text-ink">{label}</span>;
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
            <p
              className={cn(
                "text-label-sm",
                task.gates.some(isNeedsGate) ? "text-warning" : "text-danger",
              )}
            >
              {task.gates.map(humanGate).join(" · ")}
            </p>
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
