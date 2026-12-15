"use client";

import { Pin } from "lucide-react";
import type { ReactNode } from "react";
import type { components } from "@/api/schema";
import { MarkerAI, MarkerAuto, formatDuration, formatTime } from "@/design/components";
import { BLOCK_STYLES, type BlockKind } from "@/design/blockStyles";
import { cn } from "@/lib/cn";

export type Block = components["schemas"]["BlockOut"];

/** `pinned` is a placement state wearing a task chunk's colours, not a kind. */
function styleKind(block: Block): BlockKind {
  return block.kind === "pinned" ? "task_chunk" : block.kind;
}

/**
 * One scheduled block (plan 08 shared building blocks): kind styling from
 * `blockStyles`, title, subtitle, time range, attribution markers and the pin
 * badge. Colour is never the only signal — the kind icon and label ride
 * along. Used by the Today timeline, the week grid, the agenda and review.
 */
export function BlockCard({
  block,
  timeZone,
  actions,
  onOpen,
  className,
  dense = false,
  footerTime = false,
}: {
  block: Block;
  timeZone: string;
  actions?: ReactNode;
  onOpen?: (block: Block) => void;
  className?: string;
  /** Short slots (week grid): title + time only, no meta line to clip. */
  dense?: boolean;
  /** Tall week blocks: the time range sits bottom-left inside the block. */
  footerTime?: boolean;
}) {
  const style = BLOCK_STYLES[styleKind(block)];
  const Icon = style.icon;
  const flagged = block.overflow;

  return (
    <article
      data-testid="block-card"
      data-kind={block.kind}
      role={onOpen ? "button" : undefined}
      tabIndex={onOpen ? 0 : undefined}
      onClick={onOpen ? () => onOpen(block) : undefined}
      onKeyDown={
        onOpen
          ? (event) => {
              if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                onOpen(block);
              }
            }
          : undefined
      }
      className={cn(
        "flex w-full items-stretch gap-2 text-left",
        onOpen && "cursor-pointer",
        className,
      )}
      style={{ background: `var(${style.bgVar})` }}
    >
      <span
        aria-hidden
        className="w-1 shrink-0 rounded-full"
        style={{ background: `var(${block.pinned ? PINNED_VAR : style.colorVar})` }}
      />
      <div className="flex h-full min-w-0 flex-1 flex-col overflow-hidden py-1 pr-2">
        <div className="flex items-center gap-1.5">
          <Icon
            aria-hidden
            className="size-3.5 shrink-0"
            style={{ color: `var(${style.colorVar})` }}
          />
          <span className="min-w-0 truncate text-body-sm font-medium text-foreground">
            {block.title}
          </span>
          {block.pinned ? (
            <span className="inline-flex items-center gap-0.5 text-label-sm text-muted">
              <Pin aria-hidden className="size-3" /> pinned
            </span>
          ) : null}
          {block.is_ai ? (
            <MarkerAI tokenName={block.rule ?? "agent"} at={block.start} timeZone={timeZone} />
          ) : null}
          {block.is_auto ? (
            <MarkerAuto
              tokenName={block.rule ?? "automatic"}
              at={block.start}
              timeZone={timeZone}
            />
          ) : null}
          {flagged ? (
            <span className="text-label-sm font-semibold text-danger">FLAGGED</span>
          ) : null}
          {/* Short slots (dense) show the title alone: at half a week column —
              which is what a lane gives an overlapping block — a title plus a
              duration only ellipsises both. */}
          {!footerTime && !dense ? (
            <span className="ml-auto shrink-0 text-label-sm whitespace-nowrap text-muted tabular-nums">
              {`${formatTime(block.start, timeZone)}–${formatTime(block.end, timeZone)}`}
            </span>
          ) : null}
        </div>
        {!dense ? (
          <p className="truncate text-label-sm text-muted tabular-nums">
            {style.label}
            {block.subtitle ? ` · ${block.subtitle}` : style.subtitle ? ` · ${style.subtitle}` : ""}
            {block.compressed_from
              ? ` · compressed from ${formatDuration(block.compressed_from)}`
              : ""}{" "}
            · {formatDuration(block.minutes, { compact: true })}
          </p>
        ) : null}
        {footerTime ? (
          <p className="mt-auto truncate text-label-sm text-muted tabular-nums">
            {formatTime(block.start, timeZone)}–{formatTime(block.end, timeZone)}
          </p>
        ) : null}
      </div>
      {actions ? (
        <div
          className="flex shrink-0 items-center gap-1 pr-1"
          onClick={(event) => event.stopPropagation()}
          onKeyDown={(event) => event.stopPropagation()}
        >
          {actions}
        </div>
      ) : null}
    </article>
  );
}

const PINNED_VAR = "--pinned" as const;
