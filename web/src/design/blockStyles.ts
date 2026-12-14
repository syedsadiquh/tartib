import { Briefcase, CheckSquare, Moon, MoonStar, Pin, Repeat } from "lucide-react";
import type { LucideIcon } from "lucide-react";

/**
 * The block colour mapping from plan 07 §1: one place that answers "what does a
 * meeting look like" for the timeline, the week grid, the agenda and the review
 * overlay. Colour is never the only signal — every kind carries an icon and a
 * text label as well (sheet: "Color is never the sole signal").
 *
 * The `*Var` fields are CSS custom properties, so a caller writes
 * `style={{ background: style.bgVar }}` and the theme swap does the rest.
 */

export type BlockKind = "meeting" | "prayer" | "qada" | "habit" | "task_chunk";

export type BlockStyle = {
  kind: BlockKind;
  /** Human label, always rendered next to the tint. */
  label: string;
  icon: LucideIcon;
  /** Left bar / accent colour. */
  colorVar: `--${string}`;
  /** Fill behind the block. */
  bgVar: `--${string}`;
  /** Meetings are read-only: they come from Google, not from us. */
  readOnly?: boolean;
  /** Qada is drawn filled; proposals are the hollow ones. */
  filled?: boolean;
  /** Prayers render as pills on the timeline. */
  pill?: boolean;
  /** Shown under the title when the habit sits at its floor. */
  subtitle?: string;
};

export const BLOCK_STYLES: Record<BlockKind, BlockStyle> = {
  meeting: {
    kind: "meeting",
    label: "Meeting",
    icon: Briefcase,
    colorVar: "--meeting",
    bgVar: "--meeting-bg",
    readOnly: true,
  },
  prayer: {
    kind: "prayer",
    label: "Prayer",
    icon: Moon,
    colorVar: "--prayer",
    bgVar: "--prayer-bg",
    pill: true,
  },
  qada: {
    kind: "qada",
    label: "Qada",
    icon: MoonStar,
    colorVar: "--qada",
    bgVar: "--prayer-bg",
    filled: true,
  },
  habit: {
    kind: "habit",
    label: "Habit",
    icon: Repeat,
    colorVar: "--habit",
    bgVar: "--habit-bg",
    subtitle: "min protected",
  },
  task_chunk: {
    kind: "task_chunk",
    label: "Task",
    icon: CheckSquare,
    colorVar: "--task",
    bgVar: "--task-bg",
  },
};

export const BLOCK_KINDS = Object.keys(BLOCK_STYLES) as BlockKind[];

/** Pinned blocks keep their kind's fill and take the pin badge + pin tint. */
export const PINNED = { icon: Pin, colorVar: "--pinned" } as const;

export type ProposalTag = "NEW" | "MOVED" | "RESIZED" | "REMOVED";

/**
 * A proposal is a hollow ghost in the kind's own colour (D-28), distinguished
 * from qada by fill — ghosts are hollow, qada is filled — and by its tag, never
 * by dashes alone.
 */
export function proposalStyle(kind: BlockKind): {
  borderVar: `--${string}`;
  background: "transparent";
  tag: ProposalTag;
} {
  return { borderVar: BLOCK_STYLES[kind].colorVar, background: "transparent", tag: "NEW" };
}

export function blockStyle(kind: BlockKind): BlockStyle {
  return BLOCK_STYLES[kind];
}
