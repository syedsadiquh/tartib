"use client";

import { useState } from "react";
import { Button, Sheet, Switch, formatDuration } from "@/design/components";
import { useCalendars } from "@/api/hooks/useCapture";
import { useCreateHabit, usePatchHabit } from "@/api/hooks/useHabitActions";
import { useSettings } from "@/api/hooks/useMe";
import { useBreakpoint } from "@/shell/useBreakpoint";
import { parseDurationText } from "@/features/capture/parse";
import { cn } from "@/lib/cn";
import type { components } from "@/api/schema";

export type Habit = components["schemas"]["HabitOut"];

const DAY_LETTERS = ["M", "T", "W", "T", "F", "S", "S"];

/**
 * The habit editor (WEB-17): a sheet on mobile, right-hand sheet on desktop.
 * Create posts once; editing a saved habit patches on change, field by field.
 * A hard habit (min == ideal) can never be compressible — the switch disables.
 */
export function HabitEditor({
  habit,
  open,
  onClose,
}: {
  /** Null habit = create mode. */
  habit: Habit | null;
  open: boolean;
  onClose: () => void;
}) {
  const mode = useBreakpoint();
  const settings = useSettings();
  const calendars = useCalendars();
  const create = useCreateHabit();
  const patch = usePatchHabit();

  const [name, setName] = useState(habit?.name ?? "");
  const [days, setDays] = useState<number[]>(habit?.weekdays ?? [1, 2, 3, 4, 5, 6]);
  const [idealText, setIdealText] = useState(habit ? formatDuration(habit.ideal_min) : "");
  const [minText, setMinText] = useState(habit ? formatDuration(habit.min_min) : "");
  const [notBefore, setNotBefore] = useState(habit?.not_before?.slice(0, 5) ?? "06:00");
  const [notAfter, setNotAfter] = useState(habit?.not_after?.slice(0, 5) ?? "09:00");
  const [idealTime, setIdealTime] = useState(habit?.ideal_time?.slice(0, 5) ?? "");
  const [priorityKey, setPriorityKey] = useState(habit?.priority_key ?? "");
  const [compressible, setCompressible] = useState(habit?.compressible ?? true);
  const [calendarId, setCalendarId] = useState(habit?.calendar_id ?? "");

  const vocabulary = (((settings.data ?? {}) as Record<string, unknown>)["vocabulary"] ?? []) as {
    kind?: string;
    key?: string;
    label?: string;
    enabled?: boolean;
  }[];
  const priorities = vocabulary.filter((v) => v.kind === "priority" && v.enabled !== false);

  const idealMin = parseDurationText(idealText);
  const minMin = parseDurationText(minText);
  const isHard = idealMin != null && minMin != null && idealMin === minMin;

  const patchField = (body: Record<string, unknown>) => {
    if (habit) patch.mutate({ habitId: habit.id, body: body as never });
  };

  const toggleDay = (day: number) => {
    const next = days.includes(day)
      ? days.filter((d) => d !== day)
      : [...days, day].sort((a, b) => a - b);
    setDays(next);
    patchField({ weekdays: next });
  };

  const submitCreate = async () => {
    await create.mutateAsync({
      name: name.trim(),
      weekdays: days,
      ideal_min: idealMin ?? 0,
      min_min: minMin,
      not_before: notBefore || null,
      not_after: notAfter || null,
      ideal_time: idealTime || null,
      priority_key: priorityKey || null,
      compressible: isHard ? false : compressible,
      calendar_id: calendarId || null,
    });
    onClose();
  };

  const fieldClass =
    "h-9 w-full rounded-control border border-hairline bg-surface-2 px-2 text-body-sm text-ink";
  const labelClass = "text-label-sm font-semibold tracking-[0.6px] text-muted uppercase";

  return (
    <Sheet
      open={open}
      onOpenChange={(o) => {
        if (!o) onClose();
      }}
      side={mode === "mobile" ? "bottom" : "right"}
      title={habit ? "Edit habit" : "New habit"}
    >
      <div className="flex flex-col gap-3">
        <label className="flex flex-col gap-1">
          <span className={labelClass}>Name</span>
          <input
            aria-label="Name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            onBlur={() => patchField({ name: name.trim() })}
            className={fieldClass}
          />
        </label>

        <div className="flex flex-col gap-1">
          <span className={labelClass}>Days</span>
          <div className="flex gap-1">
            {DAY_LETTERS.map((letter, i) => {
              const day = i + 1;
              const active = days.includes(day);
              return (
                <button
                  key={day}
                  type="button"
                  aria-pressed={active}
                  aria-label={`Weekday ${letter} ${day}`}
                  onClick={() => toggleDay(day)}
                  className={cn(
                    "size-8 rounded-full text-label-lg font-semibold",
                    active
                      ? "bg-primary text-on-primary"
                      : "bg-surface-2 text-muted hover:text-ink",
                  )}
                >
                  {letter}
                </button>
              );
            })}
          </div>
        </div>

        <div className="grid grid-cols-2 gap-2">
          <label className="flex flex-col gap-1">
            <span className={labelClass}>Ideal duration</span>
            <input
              aria-label="Ideal duration"
              value={idealText}
              onChange={(e) => setIdealText(e.target.value)}
              onBlur={() => {
                if (idealMin != null) patchField({ ideal_min: idealMin });
              }}
              placeholder="3h"
              className={fieldClass}
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className={labelClass}>Minimum</span>
            <input
              aria-label="Minimum"
              value={minText}
              onChange={(e) => setMinText(e.target.value)}
              onBlur={() => {
                if (minMin != null) patchField({ min_min: minMin });
              }}
              placeholder="60m"
              className={fieldClass}
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className={labelClass}>Not before</span>
            <input
              aria-label="Not before"
              type="time"
              value={notBefore}
              onChange={(e) => setNotBefore(e.target.value)}
              onBlur={() => patchField({ not_before: notBefore || null })}
              className={fieldClass}
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className={labelClass}>Not after</span>
            <input
              aria-label="Not after"
              type="time"
              value={notAfter}
              onChange={(e) => setNotAfter(e.target.value)}
              onBlur={() => patchField({ not_after: notAfter || null })}
              className={fieldClass}
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className={labelClass}>Ideal time</span>
            <input
              aria-label="Ideal time"
              type="time"
              value={idealTime}
              onChange={(e) => setIdealTime(e.target.value)}
              onBlur={() => patchField({ ideal_time: idealTime || null })}
              className={fieldClass}
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className={labelClass}>Priority</span>
            <select
              aria-label="Priority"
              value={priorityKey}
              onChange={(e) => {
                setPriorityKey(e.target.value);
                patchField({ priority_key: e.target.value || null });
              }}
              className={fieldClass}
            >
              <option value="">—</option>
              {priorities.map((v) => (
                <option key={v.key} value={v.key}>
                  {v.label ?? v.key}
                </option>
              ))}
            </select>
          </label>
        </div>

        <Switch
          label="Compressible"
          description={
            isHard
              ? "Hard habit — minimum equals ideal, so it never shrinks."
              : "Under pressure this habit shrinks toward its minimum instead of being displaced."
          }
          checked={isHard ? false : compressible}
          disabled={isHard}
          onCheckedChange={(value) => {
            setCompressible(value);
            patchField({ compressible: value });
          }}
        />

        <label className="flex flex-col gap-1">
          <span className={labelClass}>Calendar</span>
          <select
            aria-label="Calendar"
            value={calendarId}
            onChange={(e) => {
              setCalendarId(e.target.value);
              patchField({ calendar_id: e.target.value || null });
            }}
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

        <p className="text-body-sm text-muted" data-testid="habit-preview">
          {isHard
            ? "Never compressible — this habit keeps its full length."
            : minMin != null
              ? `Under pressure compresses to ${formatDuration(minMin, { compact: true })}.`
              : "Under pressure compresses toward its minimum instead of being displaced."}
        </p>

        {create.isError ? (
          <p role="alert" className="text-body-sm text-danger">
            {(create.error as { message?: string })?.message ?? "Could not save this habit."}
          </p>
        ) : null}

        {!habit ? (
          <Button
            onClick={() => void submitCreate()}
            loading={create.isPending}
            disabled={!name.trim() || idealMin == null}
          >
            Create habit
          </Button>
        ) : null}
      </div>
    </Sheet>
  );
}
