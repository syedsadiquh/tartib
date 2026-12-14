/**
 * Metadata for the design system: which tokens exist, what they are for, and the
 * type scale. The values themselves live in `tokens.css` — one source, one file
 * — and `tokens.test.ts` fails if this list and that file drift apart.
 *
 * The sheet (D-96) defines 20 base tokens per theme; everything else here is
 * derived from them and marked as such.
 */

/** The sheet's own token names, in the order the sheet lists them. */
export const BASE_TOKENS = [
  "canvas",
  "surface-1",
  "surface-2",
  "surface-3",
  "ink",
  "muted",
  "hairline",
  "primary",
  "on-primary",
  "accent-soft",
  "violet",
  "teal",
  "amber",
  "slateblock",
  "error",
  "on-error",
  "warning",
  "on-warning",
  "success",
  "on-success",
] as const;

export type BaseToken = (typeof BASE_TOKENS)[number];

/** Tokens that are derived or mapped, so the preview can label them honestly. */
export const DERIVED_TOKENS = [
  "task",
  "task-bg",
  "habit",
  "habit-bg",
  "prayer",
  "prayer-bg",
  "qada",
  "meeting",
  "meeting-bg",
  "pinned",
  "flag",
  "flag-bg",
  "warn",
  "ok",
  "info",
  "ai",
  "auto",
  "line-strong",
  "text-faint",
] as const;

export const TYPE_SCALE = [
  {
    name: "headline-lg",
    family: "sans",
    size: "22/28",
    weight: 600,
    tracking: "-0.3px",
    sample: "Today Sat 22 Nov",
  },
  {
    name: "headline-md",
    family: "sans",
    size: "16/22",
    weight: 600,
    tracking: "-0.1px",
    sample: "W2D5 Vulnerability scanning",
  },
  {
    name: "title-sm",
    family: "sans",
    size: "14/20",
    weight: 600,
    tracking: "0",
    sample: "Dhuhr · Next prayer",
  },
  {
    name: "body-md",
    family: "sans",
    size: "13/19",
    weight: 400,
    tracking: "0",
    sample: "Habits compress to minimum before flagging tasks.",
  },
  {
    name: "body-sm",
    family: "sans",
    size: "12/17",
    weight: 400,
    tracking: "0",
    sample: "Secondary metadata and consequence preview",
  },
  {
    name: "label-lg",
    family: "sans",
    size: "12/16",
    weight: 600,
    tracking: "+0.1px",
    sample: "Accept plan",
  },
  {
    name: "label-sm",
    family: "sans",
    size: "11/15",
    weight: 600,
    tracking: "+0.6px",
    sample: "PRIORITY ORDER",
  },
  {
    name: "mono-lg",
    family: "mono",
    size: "18/22",
    weight: 600,
    tracking: "-0.2px",
    sample: "09:41–12:00",
  },
  {
    name: "mono-md",
    family: "mono",
    size: "13/18",
    weight: 500,
    tracking: "0",
    sample: "2h 19m · 18:30–20:30",
  },
  {
    name: "mono-sm",
    family: "mono",
    size: "11/14",
    weight: 500,
    tracking: "+0.1px",
    sample: "30m short · 12d streak",
  },
] as const;

export const RADII = [
  { name: "sm", value: "8px", use: "chips, small controls" },
  { name: "control", value: "13px", use: "buttons, inputs, DEFAULT" },
  { name: "card", value: "18px", use: "cards, toasts, badges" },
  { name: "panel", value: "22px", use: "panels, sheets, rail" },
  { name: "full", value: "9999px", use: "pills, dots" },
] as const;

export const THEMES = ["dark", "light"] as const;
export type Theme = (typeof THEMES)[number];
