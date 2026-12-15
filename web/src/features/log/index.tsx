"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Button, ErrorState, Marker, Skeleton, formatTime } from "@/design/components";
import { useEngineLog, useUndoToken, type EngineLogItem, type LogActor } from "@/api/hooks/useLog";
import { useTimezone, useWeekStartsOn } from "@/api/hooks/useMe";
import { startOfWeek, todayKey, zonedDayStartIso } from "@/lib/time";
import { cn } from "@/lib/cn";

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
 * Engine log (WEB-22): every automatic decision with the rule it used.
 * Server-side category/actor/range filters, cursor paging by scroll,
 * AI/AUTO attribution markers, and an Undo button while a row's token is
 * live. Rows expand in place — the log DTO carries no subject id, so the
 * detail (rule + effect) is shown inline rather than in a subject drawer.
 */
export function EngineLogScreen() {
  const timeZone = useTimezone();
  const weekStartsOn = useWeekStartsOn();
  const [range, setRange] = useState<"today" | "week">("today");
  const [category, setCategory] = useState<string | undefined>(undefined);
  const [actor, setActor] = useState<LogActor>("any");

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

  return (
    <div className="p-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h1 className="text-title-lg font-semibold text-ink">Engine log</h1>
          <p className="text-body-sm text-muted">
            Every automatic decision, the rule it used, and what it cost
          </p>
        </div>
        <div className="flex gap-1" role="group" aria-label="Range">
          {(["today", "week"] as const).map((r) => (
            <button
              key={r}
              type="button"
              aria-pressed={range === r}
              onClick={() => setRange(r)}
              className={cn(
                "rounded-full px-2.5 py-1 text-label-md font-medium capitalize",
                range === r
                  ? "bg-primary text-on-primary"
                  : "bg-surface-2 text-muted hover:text-ink",
              )}
            >
              {r}
            </button>
          ))}
        </div>
      </div>

      <div
        className="mt-3 flex flex-wrap items-center gap-1"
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
                "rounded-full px-2.5 py-1 text-label-md font-medium",
                active ? "bg-primary text-on-primary" : "bg-surface-2 text-muted hover:text-ink",
              )}
            >
              {chip.label} <span className="tabular-nums opacity-80">{count}</span>
            </button>
          );
        })}
        <span className="mx-1 h-4 w-px bg-hairline" aria-hidden />
        <label className="sr-only" htmlFor="log-actor">
          Actor
        </label>
        <select
          id="log-actor"
          value={actor}
          onChange={(e) => setActor(e.target.value as LogActor)}
          className="h-8 rounded-full border border-hairline bg-surface-2 px-2 text-label-md text-ink"
        >
          {ACTORS.map((a) => (
            <option key={a.value} value={a.value}>
              {a.label}
            </option>
          ))}
        </select>
      </div>

      {log.isLoading ? <Skeleton lines={10} className="mt-4" /> : null}
      {log.isError ? (
        <ErrorState
          title="Engine log did not load"
          message="The decision log could not be read."
          onRetry={() => void log.refetch()}
          className="mt-4"
        />
      ) : null}

      {!log.isLoading && !log.isError && items.length === 0 ? (
        <p className="mt-6 text-body-md text-muted">No decisions in this range yet.</p>
      ) : null}

      <ol className="mt-3 flex flex-col">
        {items.map((item) => (
          <LogRow key={item.id} item={item} timeZone={timeZone} />
        ))}
      </ol>

      <div ref={sentinelRef} className="py-4 text-center">
        {log.isFetchingNextPage ? <Skeleton lines={2} /> : null}
        {log.hasNextPage && !log.isFetchingNextPage ? (
          <Button size="sm" variant="secondary" onClick={() => void log.fetchNextPage()}>
            Load more
          </Button>
        ) : null}
      </div>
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

function LogRow({ item, timeZone }: { item: EngineLogItem; timeZone: string }) {
  const [open, setOpen] = useState(false);
  const undo = useUndoToken();
  const badge = CATEGORY_BADGE[item.category] ?? {
    label: item.category.toUpperCase().replace(/_/g, " "),
    className: "border-hairline text-muted",
  };
  const effect = effectSummary(item.effect);

  return (
    <li className="border-b border-hairline py-2">
      <div className="flex items-start gap-3">
        <span className="w-14 shrink-0 font-mono text-mono-sm text-muted tabular-nums">
          {formatTime(item.ts, timeZone)}
        </span>
        <span
          className={cn(
            "mt-0.5 shrink-0 rounded-full border px-1.5 py-0.5 text-label-sm font-semibold tracking-[0.4px]",
            badge.className,
          )}
        >
          {badge.label}
        </span>
        <button
          type="button"
          className="min-w-0 flex-1 text-left"
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
        >
          <span className="block truncate text-body-md font-medium text-ink">{item.title}</span>
          {item.detail ? (
            <span className="block truncate text-body-sm text-muted">{item.detail}</span>
          ) : null}
          {open ? (
            <span className="mt-1 block text-body-sm text-muted">
              Rule <span className="font-mono text-ink">{item.rule}</span> · actor {item.actor}
              {effect ? <> · {effect}</> : null}
            </span>
          ) : null}
        </button>
        <span className="flex shrink-0 items-center gap-1.5">
          {effect && !open ? (
            <span className="hidden max-w-56 truncate text-body-sm text-muted tabular-nums lg:block">
              {effect}
            </span>
          ) : null}
          {item.is_ai ? (
            <Marker kind="ai" tokenName={item.rule} at={item.ts} timeZone={timeZone} />
          ) : null}
          {item.auto_approved ? (
            <Marker kind="auto" tokenName={item.rule} at={item.ts} timeZone={timeZone} />
          ) : null}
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
