"use client";

import { useState } from "react";
import { Ghost } from "lucide-react";
import { formatTime } from "@/design/components";
import { BLOCK_STYLES, type BlockKind } from "@/design/blockStyles";
import { cn } from "@/lib/cn";
import type { components } from "@/api/schema";

export type Proposal = components["schemas"]["ProposalBlockOut"];

/**
 * Proposal ghosts (WEB-20, the trust loop): the proposed plan drawn in place
 * as hollow dashed blocks — a ghost at `to`, the faded original at `from`
 * for moves/resizes, a struck-through original for deletes. Ghosts are
 * proposals only; nothing is written until Apply.
 */

export type GhostInterval = { start: string; end: string };

export function ghostInterval(proposal: Proposal): GhostInterval | null {
  const to = proposal.to_interval as GhostInterval | null | undefined;
  if (to?.start && to?.end) return to;
  const from = proposal.from_interval as GhostInterval | null | undefined;
  return from?.start && from?.end ? from : null;
}

export function originalInterval(proposal: Proposal): GhostInterval | null {
  if (proposal.kind === "create") return null;
  const from = proposal.from_interval as GhostInterval | null | undefined;
  return from?.start && from?.end ? from : null;
}

const KIND_TAG: Record<Proposal["kind"], string> = {
  create: "NEW",
  move: "MOVED",
  resize: "RESIZED",
  delete: "DELETE",
};

export function ProposalGhost({
  proposal,
  timeZone,
  faded = false,
  dense = false,
  onOpen,
}: {
  proposal: Proposal;
  timeZone: string;
  /** The pre-change block: faded (move/resize) or struck through (delete). */
  faded?: boolean;
  /** Short slots: title only — the time line would clip at true height. */
  dense?: boolean;
  onOpen?: (proposal: Proposal) => void;
}) {
  const kind = (
    proposal.block_kind in BLOCK_STYLES ? proposal.block_kind : "task_chunk"
  ) as BlockKind;
  const style = BLOCK_STYLES[kind];
  const interval = faded ? originalInterval(proposal) : ghostInterval(proposal);
  if (!interval) return null;
  const struck = faded && proposal.kind === "delete";

  const content = (
    <>
      <span className="flex items-center gap-1">
        <style.icon
          aria-hidden
          className="size-3 shrink-0"
          style={{ color: `var(${style.colorVar})` }}
        />
        <span className={cn("truncate text-label-lg font-medium", struck && "line-through")}>
          {proposal.title}
        </span>
      </span>
      {!dense ? (
        <span className="block truncate text-label-sm text-muted tabular-nums">
          {KIND_TAG[proposal.kind]} · {formatTime(interval.start, timeZone)}–
          {formatTime(interval.end, timeZone)}
        </span>
      ) : null}
    </>
  );

  // Same corner language as the block underneath: prayers are pills, every
  // other block sits at the card radius. A ghost with square corners reads as
  // a different kind of object than the block it is proposing.
  const className = cn(
    "flex h-full w-full flex-col overflow-hidden px-1.5 py-1 text-left",
    style.pill ? "rounded-full" : "rounded-card",
    faded ? "opacity-45" : "border-2 border-dashed bg-surface-1/90",
  );
  const borderStyle = faded ? undefined : { borderColor: `var(${style.colorVar})` };

  return onOpen ? (
    <button
      type="button"
      data-testid="proposal-ghost"
      onClick={() => onOpen(proposal)}
      className={className}
      style={borderStyle}
      aria-label={`${KIND_TAG[proposal.kind]} ${proposal.title}`}
    >
      {content}
    </button>
  ) : (
    <div data-testid="proposal-ghost" className={className} style={borderStyle}>
      {content}
    </div>
  );
}

const STORAGE_KEY = "tartib:proposals-overlay";

/** The always-on overlay toggle, remembered across sessions (default on). */
export function useProposalOverlay(): [boolean, () => void] {
  const [on, setOn] = useState<boolean>(() => {
    try {
      return window.localStorage.getItem(STORAGE_KEY) !== "off";
    } catch {
      return true;
    }
  });
  const toggle = () =>
    setOn((prev) => {
      try {
        window.localStorage.setItem(STORAGE_KEY, prev ? "off" : "on");
      } catch {
        // storage unavailable — the toggle still works for this session
      }
      return !prev;
    });
  return [on, toggle];
}

export function ProposalToggle({ on, onToggle }: { on: boolean; onToggle: () => void }) {
  return (
    <button
      type="button"
      aria-pressed={on}
      onClick={onToggle}
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2 py-1 text-label-lg font-medium",
        on ? "bg-primary text-on-primary" : "bg-surface-2 text-muted hover:text-ink",
      )}
    >
      <Ghost aria-hidden className="size-3.5" />
      Proposals {on ? "●" : "○"}
    </button>
  );
}
