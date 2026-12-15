/**
 * Side-by-side lanes for overlapping blocks (the calendar convention).
 *
 * Two blocks that share any minute cannot be drawn full-width on top of each
 * other, so overlapping blocks are packed into lanes and each lane gets an
 * equal share of the column. The layout is computed per transitively-overlapping
 * cluster: a block at 09:00–10:00 and another at 11:00–12:00 are both alone and
 * stay full width; 09:00–10:30 and 09:30–11:00 sit side by side, half width each.
 */
import type { CSSProperties } from "react";

export type Span = { start: number; end: number };

export type LaneSlot = {
  /** 0-based lane within the cluster. */
  lane: number;
  /** How many lanes the cluster needs — the block's width is 1/lanes. */
  lanes: number;
};

/** Lanes for `items`, in the same order. Values are in the caller's own units
 *  (epoch ms or minutes since midnight) as long as they are consistent. */
export function assignLanes(items: readonly Span[]): LaneSlot[] {
  const result: LaneSlot[] = items.map(() => ({ lane: 0, lanes: 1 }));
  const order = items
    .map((item, index) => ({ item, index }))
    .sort((a, b) => a.item.start - b.item.start || a.item.end - b.item.end || a.index - b.index);

  let cluster: { index: number; start: number; end: number }[] = [];
  let clusterEnd = -Infinity;
  let laneEnds: number[] = [];
  const placed: { index: number; lane: number }[] = [];

  const flush = () => {
    const lanes = Math.max(1, Math.max(0, ...placed.map((p) => p.lane + 1)));
    for (const p of placed) result[p.index] = { lane: p.lane, lanes };
    cluster = [];
    placed.length = 0;
    laneEnds = [];
    clusterEnd = -Infinity;
  };

  for (const { item, index } of order) {
    // A new cluster starts when nothing in the current one is still running.
    if (item.start >= clusterEnd) flush();
    cluster.push({ index, start: item.start, end: item.end });
    clusterEnd = Math.max(clusterEnd, item.end);

    // First lane whose last block has already ended; otherwise a new lane.
    let lane = laneEnds.findIndex((end) => end <= item.start);
    if (lane === -1) {
      lane = laneEnds.length;
      laneEnds.push(item.end);
    } else {
      laneEnds[lane] = item.end;
    }
    placed.push({ index, lane });
  }
  flush();
  return result;
}

/** Inline style for a lane: left offset and width as percentages of the column. */
export function laneStyle(slot: LaneSlot, gapPx = 0): CSSProperties {
  const width = 100 / slot.lanes;
  return {
    left: `calc(${slot.lane * width}% + ${gapPx / 2}px)`,
    width: `calc(${width}% - ${gapPx}px)`,
  };
}
