"use client";

import { Sparkles, X } from "lucide-react";
import { useMemo, useState } from "react";
import { usePathname } from "next/navigation";
import { Button, Chip, Sheet, formatDuration, formatTime } from "@/design/components";
import { useCalendars, useCaptureParse } from "@/api/hooks/useCapture";
import { useSettings, useTimezone } from "@/api/hooks/useMe";
import { useCreateTask } from "@/api/hooks/useTaskActions";
import { useCreatePlacement } from "@/api/hooks/usePlacementActions";
import { useTasks } from "@/api/hooks/useTasks";
import { useRunPlan } from "@/api/hooks/usePlanActions";
import { useNavigate } from "@/shell/useNavigate";
import { useBreakpoint } from "@/shell/useBreakpoint";
import { dayKey, fmtDay, todayKey } from "@/lib/time";
import { cn } from "@/lib/cn";
import {
  parseDeadlineField,
  parseDurationText,
  parseLine,
  type CaptureContext,
  type ParsedCapture,
} from "./parse";

/**
 * Quick Capture (WEB-14, Figma `Tartib — Capture Sheet` 1:12723 desktop /
 * 1:12886 mobile): one natural-language line on top, parsed live by the local
 * parser into chips and the same fields the manual form edits. No network
 * while typing; the only parse call is the explicit AI button. Enter saves;
 * ⌘/Ctrl+Enter saves and runs the plan (review opens via `?review=1`, WEB-20).
 */

type VocabEntry = {
  kind?: string;
  key?: string;
  label?: string;
  enabled?: boolean;
  meta?: Record<string, unknown>;
};

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" ? (value as Record<string, unknown>) : {};
}

function strList(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((v): v is string => typeof v === "string") : [];
}

/** Convert a wall-clock date+time in `timeZone` to an ISO instant. */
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

export function CaptureSheet({
  open,
  onOpenChange,
  initialText = "",
  slot = null,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  initialText?: string;
  /** A time range picked on the week grid: the new task is pinned there on save. */
  slot?: { start: string; end: string } | null;
}) {
  const mode = useBreakpoint();
  const timeZone = useTimezone();
  const pathname = usePathname();
  const navigate = useNavigate();
  const settings = useSettings();
  const calendars = useCalendars();
  const allTasks = useTasks();
  const create = useCreateTask();
  const createPlacement = useCreatePlacement();
  const parseAi = useCaptureParse();
  const runPlan = useRunPlan();

  const [nl, setNl] = useState(initialText);
  const [title, setTitle] = useState("");
  const [estText, setEstText] = useState("");
  const [priorityKey, setPriorityKey] = useState<string>("");
  const [deadlineText, setDeadlineText] = useState("");
  const [effortKey, setEffortKey] = useState("");
  const [splitKey, setSplitKey] = useState("");
  const [minChunkText, setMinChunkText] = useState("");
  const [subjectKey, setSubjectKey] = useState("");
  const [calendarId, setCalendarId] = useState("");
  const [dependsOnId, setDependsOnId] = useState("");
  const [deferUntil, setDeferUntil] = useState("");
  const [notes, setNotes] = useState("");
  const [subtasks, setSubtasks] = useState<{ title: string; weight: string }[]>([]);
  const [moreOpen, setMoreOpen] = useState(true);
  const [aiFields, setAiFields] = useState<Set<string>>(new Set());
  const [estInvalid, setEstInvalid] = useState(false);
  const [dirtyFields, setDirtyFields] = useState<Set<string>>(new Set());
  const markDirty = (field: string) =>
    setDirtyFields((prev) => (prev.has(field) ? prev : new Set(prev).add(field)));

  const data = asRecord(settings.data);
  const taskDefaults = asRecord(data["task_defaults"]);
  const inference = asRecord(taskDefaults["inference"]);
  const llm = asRecord(data["llm"]);
  const vocabulary = (Array.isArray(data["vocabulary"]) ? data["vocabulary"] : []) as VocabEntry[];
  const vocabOfKind = (kind: string) =>
    vocabulary.filter((v) => v.kind === kind && v.enabled !== false);
  const calendarList = Array.isArray(calendars.data) ? calendars.data : [];

  const context: CaptureContext = useMemo(() => {
    const root = asRecord(settings.data);
    const defaults = asRecord(root["task_defaults"]);
    const rules = asRecord(defaults["inference"]);
    const blocks = asRecord(root["block_rules"]);
    const vocab = (Array.isArray(root["vocabulary"]) ? root["vocabulary"] : []) as VocabEntry[];
    const cals = Array.isArray(calendars.data) ? calendars.data : [];
    const subjects = vocab
      .filter((v) => v.kind === "subject" && v.enabled !== false)
      .map((entry) => ({
        key: entry.key ?? "",
        keywords: strList(entry.meta?.["keywords"]),
        defaultCalendar:
          typeof entry.meta?.["default_calendar"] === "string"
            ? (entry.meta["default_calendar"] as string)
            : null,
        defaultCalendarId:
          typeof entry.meta?.["default_calendar_id"] === "string"
            ? (entry.meta["default_calendar_id"] as string)
            : null,
        defaultEffort:
          typeof entry.meta?.["default_effort"] === "string"
            ? (entry.meta["default_effort"] as string)
            : null,
      }));
    return {
      today: todayKey(timeZone),
      priorityWords: (rules["priority_words"] as Record<string, string[]>) ?? {},
      subjects,
      fallbackSubject: (defaults["subject_key"] as string | null) ?? null,
      defaultEffort: (defaults["effort_key"] as string | null) ?? null,
      defaultSplit: (defaults["split_key"] as string) ?? "none",
      slotGranularityMin: Number(blocks["slot_granularity_min"] ?? 5),
      calendarsByName: Object.fromEntries(cals.map((c) => [c.summary.trim().toLowerCase(), c.id])),
      calendarIds: cals.map((c) => c.id),
    };
  }, [settings.data, calendars.data, timeZone]);

  const applyParsed = (parsed: ParsedCapture, onlyEmpty: boolean) => {
    const take = (field: string) =>
      !dirtyFields.has(field) && (!onlyEmpty || (title === "" && field === "title"));
    if (!onlyEmpty || title === "") {
      if (!dirtyFields.has("title")) setTitle(parsed.title);
    }
    void take;
    if (!dirtyFields.has("est"))
      setEstText(parsed.estMin != null ? formatDuration(parsed.estMin) : "");
    if (!dirtyFields.has("priority")) setPriorityKey(parsed.priorityKey ?? "");
    if (!dirtyFields.has("deadline")) setDeadlineText(parsed.deadline ?? "");
    if (!dirtyFields.has("subject")) setSubjectKey(parsed.subjectKey ?? "");
    if (!dirtyFields.has("calendar")) setCalendarId(parsed.calendarId ?? "");
    if (!dirtyFields.has("effort")) setEffortKey(parsed.effortKey ?? "");
    if (!dirtyFields.has("split")) setSplitKey(parsed.splitKey ?? "");
  };

  const onNlChange = (value: string) => {
    setNl(value);
    if (!value.trim()) return;
    applyParsed(parseLine(value, context), false);
  };

  // Settings/calendars arrive after first paint; typing before they land
  // parses against an empty context, so re-apply once when the context
  // changes (render-phase adjustment, the React-endorsed pattern).
  const [prevContext, setPrevContext] = useState(context);
  if (prevContext !== context) {
    setPrevContext(context);
    if (nl.trim()) applyParsed(parseLine(nl, context), false);
  }

  const onAiParse = () => {
    if (!nl.trim()) return;
    parseAi.mutate(
      { text: nl, useLlm: true },
      {
        onSuccess: (out) => {
          const draft = out.draft;
          const changed = new Set<string>();
          const apply = (
            field: string,
            current: string,
            next: string | null | undefined,
            set: (v: string) => void,
          ) => {
            if (next != null && String(next) !== current) {
              set(String(next));
              changed.add(field);
            }
          };
          apply("title", title, draft.title, setTitle);
          apply(
            "est",
            estText,
            draft.est_min != null ? formatDuration(draft.est_min) : null,
            setEstText,
          );
          apply("priority", priorityKey, draft.priority_key, setPriorityKey);
          apply("deadline", deadlineText, draft.deadline, setDeadlineText);
          apply("subject", subjectKey, draft.subject_key, setSubjectKey);
          apply("calendar", calendarId, draft.calendar_id, setCalendarId);
          apply("effort", effortKey, draft.effort_key, setEffortKey);
          setAiFields(changed);
        },
      },
    );
  };

  const estMin = parseDurationText(estText);
  const deadlineParsed = deadlineText ? parseDeadlineField(deadlineText, todayKey(timeZone)) : null;
  const deadlineInstant = deadlineParsed
    ? zonedIso(
        deadlineParsed.date,
        deadlineParsed.time || String(inference["deadline_time"] ?? "23:59").slice(0, 5),
        timeZone,
      )
    : null;
  const weightSum = subtasks.reduce((sum, s) => sum + (Number(s.weight) || 0), 0);

  const save = async (andPlan: boolean) => {
    const parsedEst = estText.trim() ? parseDurationText(estText) : null;
    setEstInvalid(Boolean(estText.trim()) && parsedEst == null);
    if (estText.trim() && parsedEst == null) return;
    // A slot pick pins the task on save, and a pinned block needs a writable
    // calendar: fall back to the first one the user can write to.
    const writable = (calendarList as { id: string; access_role?: string }[]).find(
      (c) => c.access_role === "owner" || c.access_role === "writer",
    );
    const routedCalendar = calendarId || (slot ? (writable?.id ?? "") : "");
    const body = {
      title: title.trim() || nl.trim(),
      state: "inbox" as const,
      notes: notes.trim(),
      est_min: parsedEst,
      priority_key: priorityKey || null,
      deadline: deadlineInstant,
      effort_key: effortKey || null,
      split_key: splitKey || null,
      subject_key: subjectKey || null,
      calendar_id: routedCalendar || null,
      min_chunk_min: minChunkText ? Number(minChunkText) : null,
      depends_on: dependsOnId ? [dependsOnId] : [],
      subtasks: subtasks
        .filter((s) => s.title.trim())
        .map((s) => ({
          name: s.title.trim(),
          weight_min: Number(s.weight) || 0,
          done: false,
          dropped: false,
        })),
      deferred_until: deferUntil || null,
    };
    let created;
    try {
      created = await create.mutateAsync(body);
    } catch {
      return; // inline error below
    }
    if (slot) {
      // Picked on the calendar (Notion-style): the task exists and its slot is
      // pinned, so the next plan keeps it there instead of re-placing it.
      try {
        await createPlacement.mutateAsync({
          taskId: created.id,
          start: slot.start,
          end: slot.end,
        });
      } catch {
        // the task is saved; a failed pin is reported by the mutation surface
      }
    }
    try {
      window.localStorage.setItem("tartib:capture:last-subject", subjectKey);
      window.localStorage.setItem("tartib:capture:last-calendar", calendarId);
    } catch {
      // storage unavailable (private mode) — defaults are a convenience, not state
    }
    onOpenChange(false);
    if (andPlan) {
      runPlan.mutate();
      navigate(`${pathname}?review=1`);
    }
  };

  const chips: { label: string; clear: () => void }[] = [];
  if (estMin != null)
    chips.push({
      label: `Est ${formatDuration(estMin)}`,
      clear: () => {
        markDirty("est");
        setEstText("");
      },
    });
  if (priorityKey)
    chips.push({
      label: `Priority ${priorityKey}`,
      clear: () => {
        markDirty("priority");
        setPriorityKey("");
      },
    });
  if (deadlineParsed)
    chips.push({
      label: `Deadline ${deadlineParsed.date}${deadlineParsed.time ? ` ${deadlineParsed.time}` : ""}`,
      clear: () => {
        markDirty("deadline");
        setDeadlineText("");
      },
    });
  if (subjectKey)
    chips.push({
      label: `Subject ${subjectKey}`,
      clear: () => {
        markDirty("subject");
        setSubjectKey("");
      },
    });
  if (calendarId) {
    const cal = calendarList.find((c) => c.id === calendarId);
    chips.push({
      label: `Calendar ${cal?.summary ?? calendarId}`,
      clear: () => {
        markDirty("calendar");
        setCalendarId("");
      },
    });
  }
  if (effortKey)
    chips.push({
      label: `Effort ${effortKey}`,
      clear: () => {
        markDirty("effort");
        setEffortKey("");
      },
    });

  const aiClass = (field: string) =>
    aiFields.has(field) ? "underline decoration-[var(--ai)] decoration-2 underline-offset-2" : "";
  const fieldClass =
    "h-9 w-full rounded-control border border-hairline bg-surface-2 px-2 text-body-sm text-ink";
  const labelClass = "text-label-sm font-semibold tracking-[0.6px] text-muted uppercase";

  return (
    <Sheet
      open={open}
      onOpenChange={onOpenChange}
      side={mode === "mobile" ? "bottom" : "center"}
      title="Quick Capture"
      description={
        slot
          ? `Pinned to ${fmtDay(dayKey(slot.start, timeZone), timeZone)} ${formatTime(slot.start, timeZone)}–${formatTime(slot.end, timeZone)} — it stays there until you move it.`
          : "Type it like you'd say it — the fields fill in as you type."
      }
    >
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          void save(false);
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
            e.preventDefault();
            void save(true);
          }
        }}
      >
        <input
          aria-label="Capture a task in natural language"
          value={nl}
          onChange={(e) => onNlChange(e.target.value)}
          placeholder="2h DBMS revision before friday, high"
          className="h-11 w-full rounded-control border border-hairline bg-surface-2 px-3 text-body-md text-ink"
        />

        {chips.length ? (
          <div className="flex flex-wrap gap-1.5" aria-label="Parsed fields">
            {chips.map((chip) => (
              <Chip key={chip.label} onClick={chip.clear} editLabel={`Clear ${chip.label}`}>
                {chip.label} <X aria-hidden className="size-3" />
              </Chip>
            ))}
          </div>
        ) : null}

        {llm["enabled"] === true ? (
          <div>
            <Button
              type="button"
              size="sm"
              variant="secondary"
              icon={<Sparkles aria-hidden className="size-3.5" />}
              onClick={onAiParse}
              loading={parseAi.isPending}
            >
              Parse with AI
            </Button>
            {parseAi.data?.llm_error ? (
              <p className="mt-1 text-label-sm text-danger">{parseAi.data.llm_error}</p>
            ) : null}
          </div>
        ) : null}

        <div className="grid grid-cols-[2fr_1fr_1fr] gap-2">
          <label className="flex flex-col gap-1">
            <span className={labelClass}>Title</span>
            <input
              aria-label="Title"
              value={title}
              onChange={(e) => {
                markDirty("title");
                setTitle(e.target.value);
              }}
              className={cn(fieldClass, aiClass("title"))}
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className={labelClass}>Estimate</span>
            <input
              aria-label="Estimate"
              value={estText}
              onChange={(e) => {
                markDirty("est");
                setEstText(e.target.value);
                setEstInvalid(false);
              }}
              onBlur={() =>
                setEstInvalid(Boolean(estText.trim()) && parseDurationText(estText) == null)
              }
              placeholder="2h"
              className={cn(fieldClass, aiClass("est"))}
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className={labelClass}>Priority</span>
            <select
              aria-label="Priority"
              value={priorityKey}
              onChange={(e) => {
                markDirty("priority");
                setPriorityKey(e.target.value);
              }}
              className={cn(fieldClass, aiClass("priority"))}
            >
              <option value="">—</option>
              {vocabOfKind("priority").map((v) => (
                <option key={v.key} value={v.key}>
                  {v.label ?? v.key}
                </option>
              ))}
            </select>
          </label>
        </div>
        {estInvalid ? (
          <p className="text-label-sm text-danger">
            Could not read that estimate — try 90m, 1h30 or 1.5h.
          </p>
        ) : null}

        <button
          type="button"
          onClick={() => setMoreOpen((v) => !v)}
          aria-expanded={moreOpen}
          className="self-start text-body-sm text-muted hover:text-ink"
        >
          {moreOpen ? "▴" : "▾"} More options (Deadline, Subtasks, Dependencies) · 10 fields
        </button>

        {moreOpen ? (
          <div className="flex flex-col gap-3 rounded-card border border-hairline bg-surface-1 p-3">
            <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
              <label className="flex flex-col gap-1">
                <span className={labelClass}>Deadline</span>
                <input
                  aria-label="Deadline"
                  value={deadlineText}
                  onChange={(e) => {
                    markDirty("deadline");
                    setDeadlineText(e.target.value);
                  }}
                  placeholder="fri, tomorrow 5pm"
                  className={cn(fieldClass, aiClass("deadline"))}
                />
              </label>
              <label className="flex flex-col gap-1">
                <span className={labelClass}>Effort</span>
                <select
                  aria-label="Effort"
                  value={effortKey}
                  onChange={(e) => {
                    markDirty("effort");
                    setEffortKey(e.target.value);
                  }}
                  className={cn(fieldClass, aiClass("effort"))}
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
                <span className={labelClass}>Split</span>
                <select
                  aria-label="Split"
                  value={splitKey}
                  onChange={(e) => {
                    markDirty("split");
                    setSplitKey(e.target.value);
                  }}
                  className={cn(fieldClass, aiClass("split"))}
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
                  value={minChunkText}
                  onChange={(e) => setMinChunkText(e.target.value)}
                  placeholder="30m"
                  className={fieldClass}
                />
              </label>
              <label className="flex flex-col gap-1">
                <span className={labelClass}>Subject</span>
                <select
                  aria-label="Subject"
                  value={subjectKey}
                  onChange={(e) => {
                    markDirty("subject");
                    setSubjectKey(e.target.value);
                  }}
                  className={cn(fieldClass, aiClass("subject"))}
                >
                  <option value="">—</option>
                  {vocabOfKind("subject").map((v) => (
                    <option key={v.key} value={v.key}>
                      {v.label ?? v.key}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex flex-col gap-1">
                <span className={labelClass}>Calendar</span>
                <select
                  aria-label="Calendar"
                  value={calendarId}
                  onChange={(e) => {
                    markDirty("calendar");
                    setCalendarId(e.target.value);
                  }}
                  className={cn(fieldClass, aiClass("calendar"))}
                >
                  <option value="">—</option>
                  {calendarList.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.summary}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex flex-col gap-1">
                <span className={labelClass}>Depends on</span>
                <select
                  aria-label="Depends on"
                  value={dependsOnId}
                  onChange={(e) => setDependsOnId(e.target.value)}
                  className={fieldClass}
                >
                  <option value="">—</option>
                  {(allTasks.data?.items ?? []).map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.title}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex flex-col gap-1">
                <span className={labelClass}>Defer until</span>
                <input
                  aria-label="Defer until"
                  type="date"
                  value={deferUntil}
                  onChange={(e) => setDeferUntil(e.target.value)}
                  className={fieldClass}
                />
              </label>
            </div>

            <div className="flex flex-col gap-1">
              <div className="flex items-center justify-between">
                <span className={labelClass}>Subtasks</span>
                {subtasks.length ? (
                  <span className="font-mono text-label-sm text-muted tabular-nums">
                    weights {subtasks.map((s) => Number(s.weight) || 0).join(" + ")} = {weightSum}
                    {estMin != null ? ` of ${estMin}` : ""}
                  </span>
                ) : null}
              </div>
              {subtasks.map((row, i) => (
                <div key={i} className="flex gap-2">
                  <input
                    aria-label={`Subtask ${i + 1} title`}
                    value={row.title}
                    onChange={(e) =>
                      setSubtasks(
                        subtasks.map((s, j) => (j === i ? { ...s, title: e.target.value } : s)),
                      )
                    }
                    className={fieldClass}
                  />
                  <input
                    aria-label={`Subtask ${i + 1} weight`}
                    value={row.weight}
                    onChange={(e) =>
                      setSubtasks(
                        subtasks.map((s, j) => (j === i ? { ...s, weight: e.target.value } : s)),
                      )
                    }
                    placeholder="W"
                    className={cn(fieldClass, "w-16")}
                  />
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    aria-label={`Remove subtask ${i + 1}`}
                    onClick={() => setSubtasks(subtasks.filter((_, j) => j !== i))}
                  >
                    <X aria-hidden className="size-3.5" />
                  </Button>
                </div>
              ))}
              <button
                type="button"
                className="self-start text-label-lg text-muted hover:text-ink"
                onClick={() => setSubtasks([...subtasks, { title: "", weight: "" }])}
              >
                + Add subtask
              </button>
            </div>

            <label className="flex flex-col gap-1">
              <span className={labelClass}>Notes</span>
              <textarea
                aria-label="Notes"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                rows={2}
                className="w-full rounded-control border border-hairline bg-surface-2 px-2 py-1.5 text-body-sm text-ink"
              />
            </label>
          </div>
        ) : null}

        {create.isError ? (
          <p role="alert" className="text-body-sm text-danger">
            {(create.error as { message?: string })?.message ??
              "Could not save — check the fields and try again."}
          </p>
        ) : null}

        <div className="flex items-center justify-between border-t border-hairline pt-3">
          <span className="text-label-sm text-muted">
            {!priorityKey || !calendarId ? "Saved to inbox — needs a calendar" : ""}
          </span>
          <div className="flex gap-2">
            <Button
              type="submit"
              variant="secondary"
              loading={create.isPending}
              title="Save (Enter)"
            >
              Save
            </Button>
            <Button
              type="button"
              loading={create.isPending}
              onClick={() => void save(true)}
              title="Save & plan (⌘Enter)"
            >
              Save &amp; plan
            </Button>
          </div>
        </div>
      </form>
    </Sheet>
  );
}
