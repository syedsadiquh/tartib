"use client";

import type { ReactNode } from "react";
import { formatTime } from "@/design/components";
import { BLOCK_STYLES, type BlockKind } from "@/design/blockStyles";
import { BlockCard, type Block } from "./BlockCard";
import { ProposalGhost, ghostInterval, originalInterval, type Proposal } from "./ProposalGhost";
import { assignLanes, laneStyle } from "@/lib/lanes";

/** The frames scale the day at 56px per hour (0.933px per minute), not 60. */
const PX_PER_HOUR = 56;
const PX_PER_MIN = PX_PER_HOUR / 60;
/** 28px is the frame's prayer-pill height — 30 minutes on this scale. A taller
 *  floor (36px = 38min) grows short blocks into their neighbours and invents
 *  overlaps the schedule does not have. */
const MIN_BLOCK_PX = 28;

/**
 * The vertical day timeline (plan 08 shared building blocks): hour gutter,
 * blocks positioned by wall-clock time, a "now" line, prayer pills, dashed
 * qada. The range covers the blocks given (05:00 → latest block end in the
 * design); an empty day still renders the hour spine so the shape is stable.
 */
export function Timeline({
  blocks,
  timeZone,
  now,
  onOpen,
  proposals = [],
  onProposalOpen,
  action,
}: {
  blocks: Block[];
  timeZone: string;
  /** Instant the now-line marks; omitted on a historical or future day. */
  now?: Date;
  onOpen?: (block: Block) => void;
  /** Proposal ghosts drawn over the day (WEB-20); empty when overlay is off. */
  proposals?: Proposal[];
  onProposalOpen?: (proposal: Proposal) => void;
  /** Screen control for the card's header row, right of the legend. */
  action?: ReactNode;
}) {
  const starts = blocks.map((b) => new Date(b.start).getTime());
  const ends = blocks.map((b) => new Date(b.end).getTime());
  // Proposal ghosts draw over the day too; the range must cover them or they
  // overflow past the card instead of sitting on the axis.
  for (const proposal of proposals) {
    for (const interval of [ghostInterval(proposal), originalInterval(proposal)]) {
      if (!interval) continue;
      starts.push(new Date(interval.start).getTime());
      ends.push(new Date(interval.end).getTime());
    }
  }
  const dayStart = blocks[0] ? new Date(blocks[0].start) : new Date();
  dayStart.setHours(5, 0, 0, 0);
  const rangeStart = Math.min(dayStart.getTime(), ...starts);
  const rangeEnd = Math.max(rangeStart + 60 * 60_000, ...ends);
  const totalMinutes = Math.max(1, Math.round((rangeEnd - rangeStart) / 60_000));

  // Marks step from the range's own start, not from the epoch: in a half-hour
  // offset zone (IST, +05:30) an epoch-aligned grid lands on :30 and the day's
  // first label reads 05:30 for a 05:00 start.
  const hourMarks: number[] = [];
  for (let t = rangeStart; t <= rangeEnd; t += 3_600_000) hourMarks.push(t);

  const nowOffset = now ? Math.round((now.getTime() - rangeStart) / 60_000) : null;

  return (
    <div data-testid="timeline" className="flex flex-col gap-3">
      <div className="flex items-center justify-between gap-2">
        <p className="text-label-sm font-semibold tracking-[0.6px] text-muted uppercase">
          Timeline · {formatTime(new Date(rangeStart).toISOString(), timeZone)} –{" "}
          {formatTime(new Date(rangeEnd).toISOString(), timeZone)}
        </p>
        <div className="hidden items-center gap-3 text-label-sm text-muted sm:flex" aria-hidden>
          <span className="flex items-center gap-1.5">
            <span className="inline-block h-2.5 w-4 rounded-[2px] border border-dashed border-hairline-strong" />
            Qada (hollow dashed)
          </span>
          <span className="flex items-center gap-1.5">
            <span className="size-1.5 rounded-full bg-primary" />
            Next prayer
          </span>
        </div>
        {action}
      </div>
      <div className="flex gap-2">
        <div
          aria-hidden
          className="relative w-14 shrink-0 text-right text-mono-sm text-muted tabular-nums"
          style={{ height: totalMinutes * PX_PER_MIN }}
        >
          {hourMarks.map((t) => (
            <span
              key={t}
              className="absolute right-0"
              style={{ top: Math.round((t - rangeStart) / 60_000) * PX_PER_MIN }}
            >
              {formatTime(new Date(t).toISOString(), timeZone)}
            </span>
          ))}
        </div>
        <div
          className="relative flex-1 border-l border-hairline"
          style={{
            height: totalMinutes * PX_PER_MIN,
            backgroundImage: "linear-gradient(to bottom, var(--hairline) 1px, transparent 1px)",
            backgroundSize: `100% ${PX_PER_HOUR}px`,
          }}
        >
          {(() => {
            // Overlapping blocks share the track in lanes, the way a calendar
            // draws a clash — side by side, not one painted over the other.
            const lanes = assignLanes(
              blocks.map((b) => ({
                start: new Date(b.start).getTime(),
                end: new Date(b.end).getTime(),
              })),
            );
            return blocks.map((block, blockIndex) => {
              const top =
                Math.round((new Date(block.start).getTime() - rangeStart) / 60_000) * PX_PER_MIN;
              const height = Math.max(
                MIN_BLOCK_PX,
                Math.round(
                  (new Date(block.end).getTime() - new Date(block.start).getTime()) / 60_000,
                ) * PX_PER_MIN,
              );
              const kind: BlockKind = block.kind === "pinned" ? "task_chunk" : block.kind;
              return (
                <div
                  key={block.id}
                  className="absolute right-0 left-0"
                  style={{
                    top,
                    height,
                    ...laneStyle(lanes[blockIndex] ?? { lane: 0, lanes: 1 }, 2),
                  }}
                >
                  {BLOCK_STYLES[kind].pill ? (
                    <PrayerPill block={block} timeZone={timeZone} onOpen={onOpen} />
                  ) : (
                    <BlockCard
                      block={block}
                      timeZone={timeZone}
                      onOpen={onOpen}
                      className={
                        kind === "qada"
                          ? "h-full rounded-card border border-dashed border-hairline-strong"
                          : "h-full overflow-hidden rounded-card"
                      }
                    />
                  )}
                </div>
              );
            });
          })()}
          {proposals.flatMap((proposal) => {
            const layers: {
              key: string;
              interval: { start: string; end: string };
              faded: boolean;
            }[] = [];
            const original = originalInterval(proposal);
            if (original)
              layers.push({ key: `${proposal.change_id}-from`, interval: original, faded: true });
            const ghost = ghostInterval(proposal);
            if (ghost)
              layers.push({ key: `${proposal.change_id}-to`, interval: ghost, faded: false });
            return layers.map(({ key, interval, faded }) => {
              const top =
                Math.round((new Date(interval.start).getTime() - rangeStart) / 60_000) * PX_PER_MIN;
              const height = Math.max(
                MIN_BLOCK_PX,
                Math.round(
                  (new Date(interval.end).getTime() - new Date(interval.start).getTime()) / 60_000,
                ) * PX_PER_MIN,
              );
              return (
                <div key={key} className="absolute right-0 left-0 z-10" style={{ top, height }}>
                  <ProposalGhost
                    proposal={proposal}
                    timeZone={timeZone}
                    faded={faded}
                    onOpen={onProposalOpen}
                  />
                </div>
              );
            });
          })}
          {nowOffset !== null && nowOffset >= 0 && nowOffset <= totalMinutes ? (
            <div
              aria-hidden
              data-testid="now-line"
              className="absolute right-0 left-0 h-px bg-danger"
              style={{ top: nowOffset * PX_PER_MIN }}
            />
          ) : null}
        </div>
      </div>
    </div>
  );
}

function PrayerPill({
  block,
  timeZone,
  onOpen,
}: {
  block: Block;
  timeZone: string;
  onOpen?: (block: Block) => void;
}) {
  const style = BLOCK_STYLES[block.kind === "pinned" ? "task_chunk" : block.kind];
  const label = block.subtitle ? `${block.title} · ${block.subtitle}` : block.title;
  return (
    <button
      type="button"
      onClick={() => onOpen?.(block)}
      disabled={!onOpen}
      className="flex h-7 w-full items-center justify-between gap-1.5 rounded-full px-2.5 text-label-lg font-medium disabled:cursor-default"
      style={{
        background: `var(${style.bgVar})`,
        color: `var(${style.colorVar})`,
        border: `1px solid var(${style.colorVar})`,
      }}
    >
      <span className="flex min-w-0 items-center gap-1.5">
        <style.icon aria-hidden className="size-3.5 shrink-0" />
        <span className="truncate">{label}</span>
      </span>
      <span className="shrink-0 tabular-nums">{formatTime(block.start, timeZone)}</span>
    </button>
  );
}
