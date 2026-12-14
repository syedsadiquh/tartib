"use client";

import { Button, Sheet, formatDuration, formatTime } from "@/design/components";
import { BLOCK_STYLES, type BlockKind } from "@/design/blockStyles";
import { useBreakpoint } from "@/shell/useBreakpoint";
import type { Block } from "./BlockCard";

/**
 * BlockDrawer (plan 08 shared building blocks): opens for any block clicked
 * on Today/Week — what it is, when it sits, and why the engine put it there
 * (`block.why`, surfaced verbatim). Kind actions that need a screen of their
 * own (pin time, split) live in the later slices that own those flows; the
 * progress gesture is shared with Today.
 */
export function BlockDrawer({
  block,
  timeZone,
  open,
  onClose,
  onProgress,
  onDone,
}: {
  block: Block | null;
  timeZone: string;
  open: boolean;
  onClose: () => void;
  onProgress?: (block: Block, minutes: 15 | 30) => void;
  onDone?: (block: Block) => void;
}) {
  const mode = useBreakpoint();
  if (!block) return null;
  const style =
    BLOCK_STYLES[block.kind === "pinned" ? ("task_chunk" satisfies BlockKind) : block.kind];
  const canProgress =
    block.kind === "task_chunk" || block.kind === "habit" || block.kind === "pinned";

  return (
    <Sheet
      open={open}
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
      side={mode === "mobile" ? "bottom" : "right"}
      title={block.title}
      description={`${style.label} · ${formatTime(block.start, timeZone)}–${formatTime(block.end, timeZone)} · ${formatDuration(block.minutes)}`}
    >
      <div className="flex flex-col gap-4">
        <dl className="grid grid-cols-2 gap-2 text-body-sm">
          <div>
            <dt className="text-label-sm text-muted">Kind</dt>
            <dd className="text-ink">{style.label}</dd>
          </div>
          <div>
            <dt className="text-label-sm text-muted">State</dt>
            <dd className="text-ink">{block.state}</dd>
          </div>
          <div>
            <dt className="text-label-sm text-muted">Time</dt>
            <dd className="tabular-nums text-ink">
              {formatTime(block.start, timeZone)}–{formatTime(block.end, timeZone)}
            </dd>
          </div>
          <div>
            <dt className="text-label-sm text-muted">Duration</dt>
            <dd className="text-ink">{formatDuration(block.minutes)}</dd>
          </div>
          {block.pinned ? (
            <div>
              <dt className="text-label-sm text-muted">Placement</dt>
              <dd className="text-ink">Pinned by you</dd>
            </div>
          ) : null}
          {block.compressed_from ? (
            <div>
              <dt className="text-label-sm text-muted">Compressed from</dt>
              <dd className="text-ink">{formatDuration(block.compressed_from)}</dd>
            </div>
          ) : null}
        </dl>

        {block.subtitle ? <p className="text-body-sm text-muted">{block.subtitle}</p> : null}

        <section aria-label="Why it landed here">
          <h3 className="text-label-sm font-semibold tracking-[0.6px] text-muted uppercase">
            Why it landed here
          </h3>
          {block.why.length ? (
            <ul className="mt-1 list-disc space-y-1 pl-5 text-body-sm text-ink">
              {block.why.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          ) : (
            <p className="mt-1 text-body-sm text-muted">No explanation recorded for this block.</p>
          )}
        </section>

        {canProgress && onProgress ? (
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="secondary" onClick={() => onProgress(block, 15)}>
              +15m
            </Button>
            <Button size="sm" variant="secondary" onClick={() => onProgress(block, 30)}>
              +30m
            </Button>
            {block.kind === "task_chunk" && onDone ? (
              <Button size="sm" onClick={() => onDone(block)}>
                Done…
              </Button>
            ) : null}
          </div>
        ) : null}
      </div>
    </Sheet>
  );
}
