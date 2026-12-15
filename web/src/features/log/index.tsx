"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { Button, Card, ErrorState, Marker, Skeleton, formatTime } from "@/design/components";
import { useEngineLog, useUndoToken, type EngineLogItem, type LogActor } from "@/api/hooks/useLog";
import { useTimezone, useWeekStartsOn } from "@/api/hooks/useMe";
import { dayKey, fmtDay, startOfWeek, todayKey, zonedDayStartIso } from "@/lib/time";
import { cn } from "@/lib/cn";
import { ShellAside, ShellHeaderSubtitle } from "@/shell/ShellSlots";

const CATEGORY_CHIPS = [
  { value: undefined, label: "All" },
  { value: "shrink", label: "Shrinks" },
  { value: "held", label: "Held" },
  { value: "prayer", label: "Prayers" },
  { value: "release", label: "Released" },
  { value: "flag", label: "Flags" },
  { value: "pin", label: "Pins" },
  { value: "apply", label: "Apply" },
] as const;

const ACTORS: { value: LogActor; label: string }[] = [
  { value: "any", label: "Anyone" },
  { value: "user", label: "Me" },
  { value: "agent", label: "Agents" },
  { value: "engine", label: "Engine" },
];

const CATEGORY_BADGE: Record<string, { label: string; className: string }> = {
  shrink: { label: "MIN SHRINK", className: "border-[var(--habit)] text-[var(--habit)]" },
  held: { label: "HELD AT FLOOR", className: "border-warning text-warning" },
  prayer: { label: "PRAYER", className: "border-[var(--prayer)] text-[var(--prayer)]" },
  release: { label: "RELEASED", className: "border-success text-success" },
  placement: { label: "STACKED", className: "border-[var(--pinned)] text-[var(--pinned)]" },
  flag: { label: "FLAG", className: "border-danger text-danger" },
  pin: { label: "PINNED", className: "border-primary text-primary" },
  apply: { label: "APPLIED", className: "border-hairline text-ink" },
  sync: { label: "SYNC", className: "border-hairline text-muted" },
  system: { label: "SYSTEM", className: "border-hairline text-muted" },
};

/**
 * Engine log (WEB-22, Figma `Tartib — Engine log` 1:9648): every automatic
 * decision with the rule it used. Filter card (range + actor segmented
 * controls, category chips), a day-grouped list card, and a detail panel
 * for the selected entry with its rule, effect and live Undo.
 */
export function EngineLogScreen() {
  const timeZone = useTimezone();
  const weekStartsOn = useWeekStartsOn();
  const [range, setRange] = useState<"today" | "week">("today");
  const [category, setCategory] = useState<string | undefined>(undefined);
  const [actor, setActor] = useState<LogActor>("any");
  const [selectedId, setSelectedId] = useState<number | null>(null);

  const today = todayKey(timeZone);
  const fromDay = range === "today" ? today : startOfWeek(today, weekStartsOn, timeZone);
  const filters = useMemo(
    () => ({
      category,
      actor,
      from: zonedDayStartIso(fromDay, timeZone),
      to: new Date().toISOString(),
    }),
    [category, actor, fromDay, timeZone],
  );
  const log = useEngineLog(filters);
  const items = useMemo(() => log.data?.pages.flatMap((p) => p.items) ?? [], [log.data]);
  const counts = log.data?.pages[0]?.counts_by_category ?? {};
  const total = Object.values(counts).reduce((a, b) => a + b, 0);
  const selected = items.find((i) => i.id === selectedId) ?? items[0] ?? null;

  const groups = useMemo(() => {
    const byDay = new Map<string, EngineLogItem[]>();
    for (const item of items) {
      const key = dayKey(new Date(item.ts), timeZone);
      byDay.set(key, [...(byDay.get(key) ?? []), item]);
    }
    return [...byDay.entries()];
  }, [items, timeZone]);

  const sentinelRef = useRef<HTMLDivElement | null>(null);
  const { hasNextPage, isFetchingNextPage, fetchNextPage } = log;
  useEffect(() => {
    const el = sentinelRef.current;
    if (!el) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries[0]?.isIntersecting && hasNextPage && !isFetchingNextPage) {
          void fetchNextPage();
        }
      },
      { rootMargin: "240px" },
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, [hasNextPage, isFetchingNextPage, fetchNextPage]);

  const segmented = (
    label: string,
    options: { value: string; label: string }[],
    value: string,
    onPick: (v: string) => void,
  ) => (
    <div
      role="group"
      aria-label={label}
      className="inline-flex items-center gap-0.5 rounded-full bg-surface-2 p-1"
    >
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          aria-pressed={value === o.value}
          onClick={() => onPick(o.value)}
          className={cn(
            "rounded-full px-3 py-1 text-label-lg font-medium whitespace-nowrap transition-colors",
            value === o.value ? "bg-surface-3 text-ink" : "text-muted hover:text-ink",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );

  return (
    <div className="flex w-full flex-col gap-4 pb-4">
      <div className="flex min-w-0 flex-col gap-4">
        <Card className="p-4">
          <ShellHeaderSubtitle>
            Every automatic decision, the rule it used, and what it cost
          </ShellHeaderSubtitle>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            {segmented(
              "Range",
              [
                { value: "today", label: "Today" },
                { value: "week", label: "Week" },
              ],
              range,
              (v) => setRange(v as "today" | "week"),
            )}
            {segmented("Actor", ACTORS, actor, (v) => setActor(v as LogActor))}
          </div>
        </Card>

        <Card className="p-3">
          <div
            className="flex flex-wrap items-center gap-1.5"
            role="group"
            aria-label="Category filters"
          >
            {CATEGORY_CHIPS.map((chip) => {
              const active = category === chip.value;
              const count = chip.value
                ? (counts[chip.value] ?? 0)
                : Object.values(counts).reduce((a, b) => a + b, 0);
              return (
                <button
                  key={chip.label}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setCategory(chip.value)}
                  className={cn(
                    "rounded-full px-3 py-1.5 text-label-lg whitespace-nowrap transition-colors",
                    active
                      ? "bg-surface-3 font-semibold text-ink"
                      : "bg-surface-2 text-muted hover:text-ink",
                  )}
                >
                  {chip.label}{" "}
                  <span className="text-label-sm tabular-nums opacity-70">{count}</span>
                </button>
              );
            })}
          </div>
        </Card>

        {log.isLoading ? <Skeleton lines={10} /> : null}
        {log.isError ? (
          <ErrorState
            title="Engine log did not load"
            message="The decision log could not be read."
            onRetry={() => void log.refetch()}
          />
        ) : null}

        {!log.isLoading && !log.isError && items.length === 0 ? (
          <p className="text-body-md text-muted">No decisions in this range yet.</p>
        ) : null}

        {items.length ? (
          <Card className="p-4">
            {groups.map(([day, dayItems]) => (
              <section key={day} aria-label={fmtDay(day, timeZone)} className="mb-4 last:mb-0">
                <div className="mb-2 flex items-center justify-between gap-2">
                  <h2 className="text-label-sm font-semibold tracking-[0.6px] text-muted uppercase">
                    {fmtDay(day, timeZone)} · Chronological
                  </h2>
                  <span className="font-mono text-mono-sm text-muted tabular-nums">
                    Showing {items.length} of {total || items.length}
                  </span>
                </div>
                <ol className="flex flex-col gap-1.5">
                  {dayItems.map((item) => (
                    <LogRow
                      key={item.id}
                      item={item}
                      timeZone={timeZone}
                      selected={item.id === selectedId}
                      onSelect={() => setSelectedId(item.id)}
                    />
                  ))}
                </ol>
              </section>
            ))}
          </Card>
        ) : null}

        <div ref={sentinelRef} className="py-2 text-center">
          {log.isFetchingNextPage ? <Skeleton lines={2} /> : null}
          {log.hasNextPage && !log.isFetchingNextPage ? (
            <Button size="sm" variant="secondary" onClick={() => void log.fetchNextPage()}>
              Load earlier entries
            </Button>
          ) : null}
        </div>
      </div>

      <ShellAside label="Log detail">
        {selected ? (
          <LogDetail item={selected} timeZone={timeZone} />
        ) : (
          <Card className="p-4">
            <p className="text-body-sm text-muted">
              Select an entry to see the rule it used, what it changed, and undo it while its token
              is live.
            </p>
          </Card>
        )}
      </ShellAside>
    </div>
  );
}

function effectSummary(effect: Record<string, unknown>): string {
  const parts: string[] = [];
  for (const [key, value] of Object.entries(effect)) {
    if (value == null) continue;
    if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") {
      parts.push(`${key}: ${value}`);
    } else if (Array.isArray(value)) {
      parts.push(`${key}: ${value.length} item${value.length === 1 ? "" : "s"}`);
    }
  }
  return parts.join(" · ");
}

function badgeFor(item: EngineLogItem) {
  return (
    CATEGORY_BADGE[item.category] ?? {
      label: item.category.toUpperCase().replace(/_/g, " "),
      className: "border-hairline text-muted",
    }
  );
}

function LogRow({
  item,
  timeZone,
  selected,
  onSelect,
}: {
  item: EngineLogItem;
  timeZone: string;
  selected: boolean;
  onSelect: () => void;
}) {
  const undo = useUndoToken();
  const badge = badgeFor(item);

  return (
    <li
      className={cn(
        "rounded-card border border-hairline bg-surface-2 px-3 py-2.5 transition-colors",
        selected && "border-primary/60 ring-2 ring-primary/30",
      )}
    >
      <div className="flex items-start gap-3">
        <span className="w-12 shrink-0 pt-0.5 font-mono text-mono-sm text-muted tabular-nums">
          {formatTime(item.ts, timeZone)}
        </span>
        <button
          type="button"
          className="min-w-0 flex-1 text-left"
          aria-pressed={selected}
          onClick={onSelect}
        >
          <span className="flex flex-wrap items-center gap-1.5">
            <span
              className={cn(
                "shrink-0 rounded-full border px-1.5 py-px text-label-sm font-semibold tracking-[0.4px] whitespace-nowrap",
                badge.className,
              )}
            >
              {badge.label}
            </span>
            {item.is_ai ? (
              <Marker kind="ai" tokenName={item.rule} at={item.ts} timeZone={timeZone} />
            ) : null}
            {item.auto_approved ? (
              <Marker kind="auto" tokenName={item.rule} at={item.ts} timeZone={timeZone} />
            ) : null}
          </span>
          <span className="mt-1 block text-body-md font-medium text-ink line-clamp-2">
            {item.title}
          </span>
          {item.detail ? (
            <span className="mt-0.5 block text-body-sm text-muted line-clamp-2">{item.detail}</span>
          ) : null}
        </button>
        <span className="flex shrink-0 flex-col items-end gap-1.5">
          {item.undo_token ? (
            <Button
              size="sm"
              variant="secondary"
              disabled={undo.isPending}
              onClick={() => undo.mutate(item.undo_token as string)}
            >
              Undo
            </Button>
          ) : null}
        </span>
      </div>
    </li>
  );
}

function LogDetail({ item, timeZone }: { item: EngineLogItem; timeZone: string }) {
  const undo = useUndoToken();
  const badge = badgeFor(item);
  const effect = effectSummary(item.effect);

  return (
    <Card className="p-4" title="Decision detail">
      <div className="flex flex-wrap items-center gap-1.5">
        <span
          className={cn(
            "shrink-0 rounded-full border px-1.5 py-px text-label-sm font-semibold tracking-[0.4px] whitespace-nowrap",
            badge.className,
          )}
        >
          {badge.label}
        </span>
        <span className="font-mono text-mono-sm text-muted tabular-nums">
          {formatTime(item.ts, timeZone)}
        </span>
        {item.is_ai ? (
          <Marker kind="ai" tokenName={item.rule} at={item.ts} timeZone={timeZone} />
        ) : null}
        {item.auto_approved ? (
          <Marker kind="auto" tokenName={item.rule} at={item.ts} timeZone={timeZone} />
        ) : null}
      </div>
      <p className="mt-2 text-title-sm font-medium text-ink">{item.title}</p>

      <h3 className="mt-4 text-label-sm font-semibold tracking-[0.6px] text-muted uppercase">
        Rule used
      </h3>
      <p className="mt-1 font-mono text-mono-sm text-ink">{item.rule}</p>
      {item.detail ? <p className="mt-1 text-body-sm text-muted">{item.detail}</p> : null}

      <h3 className="mt-4 text-label-sm font-semibold tracking-[0.6px] text-muted uppercase">
        What it changed
      </h3>
      <p className="mt-1 text-body-sm text-muted tabular-nums">{effect || "No cost recorded."}</p>
      <p className="mt-1 text-label-sm text-muted">
        Actor {item.actor}
        {item.auto_approved ? " · auto-approved" : ""}
      </p>

      <div className="mt-4 flex flex-col gap-2">
        {item.undo_token ? (
          <Button disabled={undo.isPending} onClick={() => undo.mutate(item.undo_token as string)}>
            Undo this decision
          </Button>
        ) : null}
        <Link
          href="/today"
          className="inline-flex h-9 items-center justify-center rounded-control border border-hairline bg-surface-2 px-3.5 text-label-lg font-semibold whitespace-nowrap text-ink hover:bg-surface-3"
        >
          Inspect block in Today
        </Link>
      </div>
    </Card>
  );
}
