"use client";

import { useState } from "react";
import {
  DndContext,
  PointerSensor,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
  type DragEndEvent,
} from "@dnd-kit/core";
import { ChevronDown, ChevronUp, GripVertical } from "lucide-react";
import { Button, formatTime } from "@/design/components";
import { usePrecedencePreview, useTimezone } from "@/api/hooks/useMe";
import { usePrayers } from "@/api/hooks/usePrayers";
import { todayKey } from "@/lib/time";
import { cn } from "@/lib/cn";
import {
  Banner,
  FieldGrid,
  NumberField,
  SectionShell,
  SelectField,
  SwitchField,
  TextField,
  TimeField,
} from "./fields";
import type { SectionProps } from "./sections-a";

const ITEM_META: Record<string, { label: string; description: string; tag?: string }> = {
  meetings: {
    label: "Meetings",
    description: "Google Calendar meetings — they never move.",
    tag: "read-only",
  },
  prayers: {
    label: "Prayers",
    description: "The five daily prayers at their anchors.",
    tag: "protected",
  },
  office_hours: { label: "Office hours", description: "Your working window.", tag: "protected" },
  pinned: { label: "Pinned blocks", description: "Blocks you placed yourself, by hand." },
  habits: { label: "Habits", description: "Recurring habits, shrinkable to their minimum." },
  tasks: { label: "Tasks", description: "Task chunks fill what is left." },
  backlog: { label: "Backlog", description: "Never schedules — always last.", tag: "never" },
};

/**
 * Precedence (WEB-24b, SET-5): drag rows (or use the ↑/↓ buttons) to
 * reorder who yields to whom. Backlog is fixed last. Saving requires a
 * preview of exactly this order first — the one settings change with an
 * explicit commit — and the prayer-yield warning shows before that.
 */
export function PrecedenceSection({ data, save }: SectionProps) {
  const savedOrder = (data["order"] as string[] | undefined) ?? [];
  const [order, setOrder] = useState<string[]>(savedOrder);
  const [previewedOrder, setPreviewedOrder] = useState<string[] | null>(null);
  const preview = usePrecedencePreview();
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 4 } }));

  const savedKey = savedOrder.join(",");
  const [prevSavedKey, setPrevSavedKey] = useState(savedKey);
  if (savedKey !== prevSavedKey) {
    // Server truth changed under us (reset/refetch): resync during render,
    // the React-endorsed alternative to a setState effect.
    setPrevSavedKey(savedKey);
    setOrder(savedOrder);
    setPreviewedOrder(null);
  }

  const reorder = (next: string[]) => {
    setOrder(next);
    setPreviewedOrder(null);
    preview.reset();
  };

  const move = (item: string, dir: -1 | 1) => {
    const movable = order.filter((o) => o !== "backlog");
    const i = movable.indexOf(item);
    const j = i + dir;
    if (j < 0 || j >= movable.length) return;
    [movable[i], movable[j]] = [movable[j]!, movable[i]!];
    reorder([...movable, "backlog"]);
  };

  const onDragEnd = (event: DragEndEvent) => {
    const activeItem = String(event.active.id).replace("prec:", "");
    const overItem = event.over ? String(event.over.id).replace("prec:", "") : null;
    if (!overItem || overItem === "backlog" || activeItem === overItem) return;
    const movable = order.filter((o) => o !== "backlog");
    const from = movable.indexOf(activeItem);
    const to = movable.indexOf(overItem);
    if (from < 0 || to < 0) return;
    movable.splice(from, 1);
    movable.splice(to, 0, activeItem);
    reorder([...movable, "backlog"]);
  };

  const prayerYields =
    order.indexOf("prayers") > order.indexOf("habits") && order.includes("habits");
  const previewMatches = previewedOrder != null && previewedOrder.join(",") === order.join(",");
  const summary = preview.data?.changes_this_week;

  return (
    <SectionShell
      section="precedence"
      title="Precedence"
      intro="Who yields when a day cannot hold everything, top first. Meetings and prayers are protected by default."
    >
      {prayerYields ? (
        <Banner tone="warning">
          Moving Prayers below Habits would let a habit hold a prayer slot and force a Qada. The
          engine allows it — this warning appears whenever your order causes a prayer to yield.
        </Banner>
      ) : null}

      <DndContext sensors={sensors} onDragEnd={onDragEnd}>
        <ol className="flex flex-col gap-1" aria-label="Precedence order">
          {order.map((item, index) => {
            const meta = ITEM_META[item] ?? { label: item, description: "" };
            const fixed = item === "backlog";
            return (
              <PrecedenceRow
                key={item}
                item={item}
                index={index}
                label={meta.label}
                description={meta.description}
                tag={meta.tag}
                fixed={fixed}
                onMove={(dir) => move(item, dir)}
              />
            );
          })}
        </ol>
      </DndContext>

      {preview.data ? (
        <div
          aria-label="Preview effect on this week"
          className="rounded-card border border-hairline p-3"
        >
          <h3 className="text-title-sm font-semibold text-ink">Preview effect on this week</h3>
          {preview.data.warnings.length ? (
            <ul className="mt-1 flex flex-col gap-1">
              {preview.data.warnings.map((w) => (
                <li key={w} className="text-body-sm text-warning">
                  {w}
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-1 text-body-sm text-muted">No warnings.</p>
          )}
          {summary ? (
            <p className="mt-1 text-body-sm text-muted tabular-nums">
              {summary.create + summary.move + summary.resize + summary.delete} changes this week
              {summary.create ? ` · ${summary.create} new` : ""}
              {summary.move ? ` · ${summary.move} moved` : ""}
              {summary.resize ? ` · ${summary.resize} resized` : ""}
              {summary.delete ? ` · ${summary.delete} deleted` : ""}
              {summary.flags ? ` · ${summary.flags} flags` : ""}
            </p>
          ) : null}
          {preview.data.sample_changes.slice(0, 3).map((c) => (
            <p key={c.id} className="truncate text-body-sm text-muted">
              {c.title} — {c.reason}
            </p>
          ))}
        </div>
      ) : null}
      {preview.isError ? (
        <p role="alert" className="text-body-sm text-danger">
          Preview failed — that order was not accepted.
        </p>
      ) : null}

      <div className="flex flex-wrap gap-2">
        <Button
          size="sm"
          variant="secondary"
          disabled={preview.isPending}
          onClick={() => preview.mutate(order, { onSuccess: () => setPreviewedOrder([...order]) })}
        >
          Preview effect on this week
        </Button>
        <Button
          size="sm"
          disabled={!previewMatches || preview.isPending}
          onClick={() => save("precedence", { ...data, order })}
        >
          Save order
        </Button>
        {!previewMatches ? (
          <span className="self-center text-body-sm text-muted">
            Preview this exact order to enable saving.
          </span>
        ) : null}
      </div>
    </SectionShell>
  );
}

function PrecedenceRow({
  item,
  index,
  label,
  description,
  tag,
  fixed,
  onMove,
}: {
  item: string;
  index: number;
  label: string;
  description: string;
  tag?: string;
  fixed: boolean;
  onMove: (dir: -1 | 1) => void;
}) {
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({
    id: `prec:${item}`,
    disabled: fixed,
    data: { item },
  });
  const { setNodeRef: setDropRef, isOver } = useDroppable({ id: `prec:${item}`, disabled: fixed });

  return (
    <li
      ref={setDropRef}
      data-testid={`prec-row-${item}`}
      className={cn(
        "flex items-center gap-2 rounded-card border border-hairline px-2 py-1.5",
        isOver && "ring-2 ring-primary/50",
        isDragging && "opacity-60",
      )}
      style={{ transform: transform ? `translate3d(0, ${transform.y}px, 0)` : undefined }}
    >
      <span className="w-5 text-center text-body-sm text-muted tabular-nums">{index + 1}</span>
      {!fixed ? (
        <span
          ref={setNodeRef}
          {...listeners}
          {...attributes}
          className="touch-none cursor-grab text-muted"
          aria-label={`Drag ${label}`}
        >
          <GripVertical aria-hidden className="size-4" />
        </span>
      ) : null}
      <span className="min-w-0 flex-1">
        <span className="block text-body-md font-medium text-ink">{label}</span>
        <span className="block truncate text-body-sm text-muted">{description}</span>
      </span>
      {tag ? (
        <span className="shrink-0 rounded-full bg-surface-2 px-1.5 py-0.5 text-label-sm font-semibold text-muted uppercase">
          {tag}
        </span>
      ) : null}
      {!fixed ? (
        <span className="flex shrink-0 flex-col">
          <button
            type="button"
            aria-label={`Move ${label} up`}
            onClick={() => onMove(-1)}
            className="text-muted hover:text-ink"
          >
            <ChevronUp aria-hidden className="size-4" />
          </button>
          <button
            type="button"
            aria-label={`Move ${label} down`}
            onClick={() => onMove(1)}
            className="text-muted hover:text-ink"
          >
            <ChevronDown aria-hidden className="size-4" />
          </button>
        </span>
      ) : null}
    </li>
  );
}

type PrayerConfig = {
  name: string;
  enabled: boolean;
  mode: "fixed" | "computed";
  fixed_time: string | null;
  computed_offset_min: number;
  duration_min: number;
  window_start_offset_min: number;
  window_end_offset_min: number;
  edge_min: number;
  notify_lead_min: number;
};

function minutesOf(time: string): number {
  const [h, m] = time.split(":").map(Number);
  return (h ?? 0) * 60 + (m ?? 0);
}
function hhmm(total: number): string {
  const wrapped = ((total % 1440) + 1440) % 1440;
  return `${String(Math.floor(wrapped / 60)).padStart(2, "0")}:${String(wrapped % 60).padStart(2, "0")}`;
}
function signed(min: number): string {
  return `${min > 0 ? "+" : ""}${min}m`;
}

/**
 * Prayers settings (WEB-24b, SET-6): location/method, per-prayer anchor
 * config with windows shown as absolute times where the anchor is known,
 * and today's computed-vs-fixed table from the live prayer endpoints.
 */
export function PrayersSettingsSection({ data, save }: SectionProps) {
  const section = "prayers";
  const withPatch = (patch: Record<string, unknown>) => save(section, { ...data, ...patch });
  const prayers = (data["prayers"] as PrayerConfig[] | undefined) ?? [];
  const timeZone = useTimezone();
  const today = usePrayers(todayKey(timeZone));
  const anchorByName = new Map((today.data?.prayers ?? []).map((p) => [p.name, p.anchor]));

  const setPrayer = (index: number, patch: Partial<PrayerConfig>) => {
    const next = prayers.map((p, i) => (i === index ? { ...p, ...patch } : p));
    withPatch({ prayers: next });
  };

  return (
    <SectionShell
      section={section}
      title="Prayers"
      intro="Anchors, windows and the qada rules. Disabling a prayer is allowed; dropping one is not."
    >
      <FieldGrid>
        <TextField
          label="Location name"
          value={typeof data["location_name"] === "string" ? data["location_name"] : ""}
          onSave={(v) => withPatch({ location_name: v || null })}
        />
        <NumberField
          label="Latitude"
          value={typeof data["latitude"] === "number" ? data["latitude"] : 0}
          onSave={(v) => withPatch({ latitude: v })}
        />
        <NumberField
          label="Longitude"
          value={typeof data["longitude"] === "number" ? data["longitude"] : 0}
          onSave={(v) => withPatch({ longitude: v })}
        />
        <NumberField
          label="Calculation method (id)"
          value={typeof data["method_id"] === "number" ? data["method_id"] : 0}
          onSave={(v) => withPatch({ method_id: v })}
        />
        <SelectField
          label="Madhab"
          value={typeof data["madhab"] === "string" ? data["madhab"] : "shafi"}
          options={[
            { value: "shafi", label: "Shafi'i" },
            { value: "hanafi", label: "Hanafi" },
          ]}
          onSave={(v) => withPatch({ madhab: v })}
        />
      </FieldGrid>
      <FieldGrid>
        <SwitchField
          label="Jummah overrides Dhuhr on Friday"
          checked={data["jummah_overrides_dhuhr"] === true}
          onSave={(v) => withPatch({ jummah_overrides_dhuhr: v })}
        />
        <NumberField
          label="Qada cap per day"
          value={typeof data["qada_cap_per_day"] === "number" ? data["qada_cap_per_day"] : 0}
          min={0}
          onSave={(v) => withPatch({ qada_cap_per_day: v })}
        />
        <NumberField
          label="Qada gap (minutes)"
          value={typeof data["qada_gap_min"] === "number" ? data["qada_gap_min"] : 0}
          min={0}
          onSave={(v) => withPatch({ qada_gap_min: v })}
        />
        <NumberField
          label="Meeting gap (minutes)"
          value={typeof data["meeting_gap_min"] === "number" ? data["meeting_gap_min"] : 0}
          min={0}
          onSave={(v) => withPatch({ meeting_gap_min: v })}
        />
        <NumberField
          label="Drift threshold (minutes)"
          value={typeof data["drift_threshold_min"] === "number" ? data["drift_threshold_min"] : 0}
          min={0}
          onSave={(v) => withPatch({ drift_threshold_min: v })}
        />
      </FieldGrid>

      <div className="flex flex-col gap-2">
        {prayers.map((prayer, i) => {
          const anchorIso = anchorByName.get(prayer.name);
          const anchorLabel =
            prayer.mode === "fixed" && prayer.fixed_time
              ? `${hhmm(minutesOf(prayer.fixed_time) + prayer.window_start_offset_min)}–${hhmm(minutesOf(prayer.fixed_time) + prayer.window_end_offset_min)}`
              : anchorIso
                ? `${formatTime(new Date(new Date(anchorIso).getTime() + prayer.window_start_offset_min * 60_000).toISOString(), timeZone)}–${formatTime(new Date(new Date(anchorIso).getTime() + prayer.window_end_offset_min * 60_000).toISOString(), timeZone)}`
                : `${signed(prayer.window_start_offset_min)} … ${signed(prayer.window_end_offset_min)}`;
          return (
            <fieldset key={prayer.name} className="rounded-card border border-hairline p-3">
              <legend className="px-1 text-body-sm font-semibold text-ink capitalize">
                {prayer.name}
              </legend>
              <div className="flex flex-wrap items-end gap-3">
                <SwitchField
                  label="Enabled"
                  checked={prayer.enabled}
                  onSave={(v) => setPrayer(i, { enabled: v })}
                />
                <SelectField
                  label="Mode"
                  value={prayer.mode}
                  options={[
                    { value: "fixed", label: "Fixed time" },
                    { value: "computed", label: "Computed" },
                  ]}
                  onSave={(v) =>
                    setPrayer(i, {
                      mode: v as PrayerConfig["mode"],
                      fixed_time: v === "fixed" ? (prayer.fixed_time ?? "13:00:00") : null,
                    })
                  }
                />
                {prayer.mode === "fixed" ? (
                  <TimeField
                    label="Fixed time"
                    value={prayer.fixed_time ?? "13:00:00"}
                    onSave={(v) => setPrayer(i, { fixed_time: v })}
                  />
                ) : (
                  <NumberField
                    label="Computed offset (min)"
                    value={prayer.computed_offset_min}
                    onSave={(v) => setPrayer(i, { computed_offset_min: v })}
                  />
                )}
                <NumberField
                  label="Duration (min)"
                  value={prayer.duration_min}
                  min={1}
                  onSave={(v) => setPrayer(i, { duration_min: v })}
                />
                <NumberField
                  label="Window start offset (min)"
                  value={prayer.window_start_offset_min}
                  onSave={(v) => setPrayer(i, { window_start_offset_min: v })}
                />
                <NumberField
                  label="Window end offset (min)"
                  value={prayer.window_end_offset_min}
                  onSave={(v) => setPrayer(i, { window_end_offset_min: v })}
                />
                <NumberField
                  label="Edge guard (min)"
                  value={prayer.edge_min}
                  min={0}
                  onSave={(v) => setPrayer(i, { edge_min: v })}
                />
                <NumberField
                  label="Notify lead (min)"
                  value={prayer.notify_lead_min}
                  min={0}
                  onSave={(v) => setPrayer(i, { notify_lead_min: v })}
                />
                <span className="text-body-sm text-muted tabular-nums">Window {anchorLabel}</span>
              </div>
            </fieldset>
          );
        })}
      </div>

      <div>
        <h3 className="text-title-sm font-semibold text-ink">Computed vs fixed — today</h3>
        {today.isLoading ? (
          <p className="text-body-sm text-muted">Loading today&apos;s prayers…</p>
        ) : null}
        {today.data ? (
          <table className="mt-2 w-full text-body-sm">
            <thead>
              <tr className="text-left text-label-sm text-muted uppercase">
                <th className="py-1 pr-2 font-semibold">Prayer</th>
                <th className="py-1 pr-2 font-semibold">Mode</th>
                <th className="py-1 pr-2 font-semibold">Anchor</th>
                <th className="py-1 font-semibold">Window</th>
              </tr>
            </thead>
            <tbody>
              {today.data.prayers.map((p) => {
                const config = prayers.find((c) => c.name === p.name);
                return (
                  <tr key={p.id} className="border-t border-hairline">
                    <td className="py-1 pr-2 text-ink">{p.label}</td>
                    <td className="py-1 pr-2 text-muted capitalize">
                      {config?.mode ?? "computed"}
                    </td>
                    <td className="py-1 pr-2 text-ink tabular-nums">
                      {formatTime(p.anchor, timeZone)}
                    </td>
                    <td className="py-1 text-muted tabular-nums">
                      {formatTime(p.window.start, timeZone)}–{formatTime(p.window.end, timeZone)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        ) : null}
      </div>
    </SectionShell>
  );
}
