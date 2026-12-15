"use client";

import { useMemo, useState } from "react";
import { Button, ConfirmDialog } from "@/design/components";
import { useRunPlan } from "@/api/hooks/usePlanActions";
import { parseLine } from "@/features/capture";
import { useTimezone } from "@/api/hooks/useMe";
import { todayKey } from "@/lib/time";
import {
  Banner,
  FieldGrid,
  NumberField,
  SectionShell,
  SelectField,
  SwitchField,
  TextField,
  TimeField,
  type SaveSection,
} from "./fields";

export type VocabEntry = {
  kind: string;
  key: string;
  label?: string;
  meta?: Record<string, unknown>;
};
export type SectionProps = {
  data: Record<string, unknown>;
  save: SaveSection;
  vocab: VocabEntry[];
  slotGranularityMin?: number;
};

function num(data: Record<string, unknown>, key: string, fallback = 0): number {
  const v = data[key];
  return typeof v === "number" ? v : fallback;
}
function str(data: Record<string, unknown>, key: string): string {
  const v = data[key];
  return typeof v === "string" ? v : "";
}
function vocabOptions(vocab: VocabEntry[], kind: string) {
  return vocab
    .filter((v) => v.kind === kind)
    .map((v) => ({ value: v.key, label: v.label ?? v.key }));
}

const WEEKDAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export function GeneralSection({ data, save }: SectionProps) {
  const section = "general";
  const withPatch = (patch: Record<string, unknown>) => save(section, { ...data, ...patch });
  return (
    <SectionShell
      section={section}
      title="General"
      intro="Timezone, when the week starts, and theme. Everything else reads these."
    >
      <FieldGrid>
        <TextField
          label="Timezone"
          value={str(data, "timezone")}
          hint="An IANA zone, e.g. Asia/Kolkata."
          onSave={(v) => v && withPatch({ timezone: v })}
        />
        <SelectField
          label="Week starts on"
          value={String(num(data, "week_starts_on", 1))}
          options={WEEKDAY_LABELS.map((label, i) => ({ value: String(i + 1), label }))}
          onSave={(v) => v && withPatch({ week_starts_on: Number(v) })}
        />
        <div className="sm:col-span-2">
          <SelectField
            label="Theme"
            value={str(data, "theme") || "system"}
            options={[
              { value: "system", label: "System" },
              { value: "dark", label: "Dark" },
              { value: "light", label: "Light" },
            ]}
            onSave={(v) => v && withPatch({ theme: v })}
          />
        </div>
      </FieldGrid>
    </SectionShell>
  );
}

type DayHours = {
  office: { start: string; end: string } | null;
  earliest_block: string;
  latest_block_end: string;
};

export function WorkingHoursSection({ data, save }: SectionProps) {
  const section = "working_hours";
  const days = (data["days"] as Record<string, DayHours> | undefined) ?? {};
  const setDay = (day: string, patch: Partial<DayHours>) =>
    save(section, { ...data, days: { ...days, [day]: { ...days[day], ...patch } } });

  return (
    <SectionShell
      section={section}
      title="Working hours"
      intro="Office windows shade the week grid; earliest/latest bound where blocks may land."
    >
      <div className="flex flex-col gap-2">
        {WEEKDAY_LABELS.map((label, i) => {
          const key = String(i + 1);
          const day = days[key];
          if (!day) return null;
          return (
            <fieldset key={key} className="rounded-card border border-hairline p-3">
              <legend className="px-1 text-body-sm font-semibold text-ink">{label}</legend>
              <div className="flex flex-wrap items-end gap-3">
                <label className="flex items-center gap-2 text-body-sm text-ink">
                  <input
                    type="checkbox"
                    aria-label={`${label} has office hours`}
                    checked={day.office != null}
                    onChange={(e) =>
                      setDay(key, {
                        office: e.target.checked ? { start: "09:00:00", end: "17:00:00" } : null,
                      })
                    }
                  />
                  Office hours
                </label>
                {day.office ? (
                  <>
                    <TimeField
                      label={`${label} office start`}
                      value={day.office.start}
                      onSave={(v) =>
                        setDay(key, { office: { start: v, end: day.office?.end ?? "17:00:00" } })
                      }
                    />
                    <TimeField
                      label={`${label} office end`}
                      value={day.office.end}
                      onSave={(v) =>
                        setDay(key, { office: { start: day.office?.start ?? "09:00:00", end: v } })
                      }
                    />
                  </>
                ) : (
                  <span className="text-body-sm text-muted">No office</span>
                )}
                <TimeField
                  label={`${label} earliest block`}
                  value={day.earliest_block}
                  onSave={(v) => setDay(key, { earliest_block: v })}
                />
                <TimeField
                  label={`${label} latest block end`}
                  value={day.latest_block_end}
                  onSave={(v) => setDay(key, { latest_block_end: v })}
                />
              </div>
            </fieldset>
          );
        })}
      </div>
    </SectionShell>
  );
}

export function BlockRulesSection({ data, save }: SectionProps) {
  const section = "block_rules";
  const withPatch = (patch: Record<string, unknown>) => save(section, { ...data, ...patch });
  const buffers = (data["buffers_by_effort"] as Record<string, number> | undefined) ?? {};
  const recompute = useRunPlan({ dropHints: true });
  const [confirming, setConfirming] = useState(false);

  return (
    <SectionShell
      section={section}
      title="Block rules"
      intro="Placement sizes and apply policy. These are the only numbers the engine has — if a number is missing here, the engine does not have it."
    >
      <Banner>
        These are the only numbers the engine has. Shrink mode is fixed to minimal — habits
        compress, prayers never do.
      </Banner>
      <FieldGrid>
        <NumberField
          label="Minimum chunk (minutes)"
          value={num(data, "min_chunk_min")}
          min={1}
          onSave={(v) => withPatch({ min_chunk_min: v })}
        />
        <NumberField
          label="Maximum chunk (minutes)"
          value={num(data, "max_chunk_min")}
          min={1}
          onSave={(v) => withPatch({ max_chunk_min: v })}
        />
        <NumberField
          label="Slot granularity (minutes)"
          value={num(data, "slot_granularity_min")}
          min={5}
          onSave={(v) => withPatch({ slot_granularity_min: v })}
        />
        <NumberField
          label="Planning window (days)"
          value={num(data, "planning_window_days")}
          min={1}
          onSave={(v) => withPatch({ planning_window_days: v })}
        />
        <NumberField
          label="Streak breaks after (skips)"
          value={num(data, "streak_break_threshold")}
          min={1}
          onSave={(v) => withPatch({ streak_break_threshold: v })}
        />
        <NumberField
          label="Re-plan debounce (seconds)"
          value={num(data, "replan_debounce_sec")}
          min={0}
          onSave={(v) => withPatch({ replan_debounce_sec: v })}
        />
        <NumberField
          label="Safe-create lead (minutes)"
          value={num(data, "safe_create_lead_min")}
          min={0}
          onSave={(v) => withPatch({ safe_create_lead_min: v })}
        />
        <SelectField
          label="Auto-apply creates"
          value={str(data, "auto_apply_creates") || "when_safe"}
          options={[
            { value: "when_safe", label: "When safe" },
            { value: "never", label: "Never — always ask" },
          ]}
          onSave={(v) => withPatch({ auto_apply_creates: v })}
        />
        <SelectField
          label="Placement order"
          value={str(data, "placement_order") || "earliest_first"}
          options={[
            { value: "earliest_first", label: "Earliest first" },
            { value: "deadline_first", label: "Deadline first" },
          ]}
          onSave={(v) => withPatch({ placement_order: v })}
        />
        <SelectField
          label="Shrink mode"
          value={str(data, "shrink_mode") || "minimal"}
          options={[{ value: "minimal", label: "Minimal (only mode)" }]}
          onSave={() => {}}
        />
      </FieldGrid>

      <FieldGrid>
        <SwitchField
          label="Auto-apply safe moves"
          description="Safe changes write to Google Calendar without asking."
          checked={data["auto_apply_safe"] === true}
          onSave={(v) => withPatch({ auto_apply_safe: v })}
        />
        <SwitchField
          label="Ask before cross-day moves"
          checked={data["ask_before_cross_day_moves"] === true}
          onSave={(v) => withPatch({ ask_before_cross_day_moves: v })}
        />
      </FieldGrid>

      <div>
        <h3 className="text-title-sm font-semibold text-ink">
          Buffer after by effort level (minutes)
        </h3>
        <FieldGrid>
          {Object.entries(buffers).map(([effort, minutes]) => (
            <NumberField
              key={effort}
              label={`Buffer · ${effort}`}
              value={minutes}
              min={0}
              onSave={(v) => withPatch({ buffers_by_effort: { ...buffers, [effort]: v } })}
            />
          ))}
        </FieldGrid>
      </div>

      <div className="rounded-card border border-danger/40 p-3">
        <h3 className="text-title-sm font-semibold text-danger">Danger zone</h3>
        <p className="mt-1 text-body-sm text-muted">
          Recompute the whole calendar from scratch. This queues a fresh plan — nothing is written
          until you review and apply it.
        </p>
        <Button size="sm" variant="secondary" className="mt-2" onClick={() => setConfirming(true)}>
          Recompute the whole calendar
        </Button>
      </div>
      <ConfirmDialog
        open={confirming}
        onOpenChange={setConfirming}
        title="Recompute the whole calendar?"
        consequence="A fresh plan is computed with no hints from the current one. The current calendar is not changed — you review the new proposal before anything applies."
        confirmLabel="Recompute"
        loading={recompute.isPending}
        onConfirm={() =>
          recompute.mutate(undefined, {
            onSuccess: () => {
              setConfirming(false);
              window.location.search = "review=1";
            },
          })
        }
      />
    </SectionShell>
  );
}

export function HabitDefaultsSection({ data, save, vocab }: SectionProps) {
  const section = "habit_defaults";
  const withPatch = (patch: Record<string, unknown>) => save(section, { ...data, ...patch });
  return (
    <SectionShell
      section={section}
      title="Habit defaults"
      intro="What a new habit starts with; each habit can override every one of these."
    >
      <FieldGrid>
        <NumberField
          label="Default minimum (minutes)"
          value={num(data, "min_min")}
          min={1}
          onSave={(v) => withPatch({ min_min: v })}
        />
        <TimeField
          label="Not before"
          value={str(data, "not_before") || "06:00:00"}
          onSave={(v) => withPatch({ not_before: v })}
        />
        <TimeField
          label="Not after"
          value={str(data, "not_after") || "22:00:00"}
          onSave={(v) => withPatch({ not_after: v })}
        />
        <SelectField
          label="Default priority"
          value={str(data, "priority_key")}
          options={vocabOptions(vocab, "priority")}
          onSave={(v) => withPatch({ priority_key: v })}
        />
      </FieldGrid>
      <SwitchField
        label="Compressible by default"
        description="The engine may shrink this habit toward its minimum on a full day."
        checked={data["compressible"] === true}
        onSave={(v) => withPatch({ compressible: v })}
      />
    </SectionShell>
  );
}

export function TaskDefaultsSection({ data, save, vocab, slotGranularityMin = 15 }: SectionProps) {
  const section = "task_defaults";
  const timeZone = useTimezone();
  const withPatch = (patch: Record<string, unknown>) => save(section, { ...data, ...patch });
  const inference = useMemo(
    () => (data["inference"] as Record<string, unknown> | undefined) ?? {},
    [data],
  );
  const [tryText, setTryText] = useState("");
  const parsed = useMemo(() => {
    if (!tryText.trim()) return null;
    return parseLine(tryText, {
      today: todayKey(timeZone),
      priorityWords: (inference["priority_words"] as Record<string, string[]>) ?? {},
      subjects: vocab
        .filter((v) => v.kind === "subject")
        .map((v) => ({
          key: v.key,
          label: v.label ?? v.key,
          keywords: (v.meta?.["keywords"] as string[] | undefined) ?? [],
        })),
      fallbackSubject: str(data, "subject_key") || null,
      defaultEffort: str(data, "effort_key") || null,
      defaultSplit: str(data, "split_key") || "single",
      slotGranularityMin,
    });
  }, [tryText, inference, vocab, data, slotGranularityMin, timeZone]);

  return (
    <SectionShell
      section={section}
      title="Task defaults"
      intro="What a captured task starts with when inference finds nothing better."
    >
      <FieldGrid>
        <SelectField
          label="Default subject"
          value={str(data, "subject_key")}
          options={vocabOptions(vocab, "subject")}
          allowEmpty
          onSave={(v) => withPatch({ subject_key: v })}
        />
        <SelectField
          label="Default priority"
          value={str(data, "priority_key")}
          options={vocabOptions(vocab, "priority")}
          allowEmpty
          onSave={(v) => withPatch({ priority_key: v })}
        />
        <SelectField
          label="Default effort"
          value={str(data, "effort_key")}
          options={vocabOptions(vocab, "effort")}
          onSave={(v) => withPatch({ effort_key: v })}
        />
        <SelectField
          label="Default split mode"
          value={str(data, "split_key")}
          options={vocabOptions(vocab, "split_mode")}
          onSave={(v) => withPatch({ split_key: v })}
        />
      </FieldGrid>

      <div>
        <h3 className="text-title-sm font-semibold text-ink">Capture inference</h3>
        <FieldGrid>
          <TimeField
            label="Assumed deadline time"
            value={str(inference, "deadline_time") || "18:00:00"}
            onSave={(v) => withPatch({ inference: { ...inference, deadline_time: v } })}
          />
          <SwitchField
            label="Estimate from a similar past task"
            checked={inference["estimate_from_last_similar"] === true}
            onSave={(v) =>
              withPatch({ inference: { ...inference, estimate_from_last_similar: v } })
            }
          />
          <TextField
            label="Deadline phrases (one per line)"
            value={((inference["deadline_phrases"] as string[] | undefined) ?? []).join("\n")}
            onSave={(v) =>
              withPatch({
                inference: {
                  ...inference,
                  deadline_phrases: v
                    .split("\n")
                    .map((s) => s.trim())
                    .filter(Boolean),
                },
              })
            }
          />
        </FieldGrid>
        <div className="mt-3">
          <label className="flex flex-col gap-1">
            <span className="text-label-sm font-semibold tracking-[0.6px] text-muted uppercase">
              Try it
            </span>
            <input
              aria-label="Try the capture parser"
              className="h-9 w-full rounded-control border border-hairline bg-surface-2 px-2 text-body-sm text-ink"
              placeholder="e.g. finish report tomorrow high"
              value={tryText}
              onChange={(e) => setTryText(e.target.value)}
            />
          </label>
          {parsed ? (
            <p className="mt-1 text-body-sm text-muted" role="status">
              Parsed title “{parsed.title}”
              {parsed.priorityKey ? ` · priority ${parsed.priorityKey}` : ""}
              {parsed.deadline ? ` · deadline ${parsed.deadline}` : ""}
              {parsed.estMin ? ` · est ${parsed.estMin}m` : ""}
            </p>
          ) : null}
        </div>
      </div>
    </SectionShell>
  );
}
