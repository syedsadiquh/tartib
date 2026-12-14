/**
 * The component library (plan 07 §2). Import from `@/design/components` — the
 * barrel keeps a screen's import list to one line and is the one place a new
 * component gets announced.
 *
 * Slice 1: the interactive primitives plus the time formatter they share.
 * Surfaces, durations and the loading/empty/error states follow in slice 2;
 * overlays, form controls and the remaining interaction primitives (Sheet,
 * Drawer, Popover, menus, LongPress, Toast…) in slice 3 of the same package.
 */

export { Badge } from "./Badge";
export type { BadgeProps, BadgeTone } from "./Badge";
export { Button } from "./Button";
export type { ButtonProps, ButtonSize, ButtonVariant } from "./Button";
export { IconButton } from "./IconButton";
export type { IconButtonProps, IconButtonSize, IconButtonVariant } from "./IconButton";
export { Marker, MarkerAI, MarkerAuto } from "./Marker";
export type { AttributionMarkerProps, MarkerProps } from "./Marker";
export { formatTime, Time } from "./Time";
export type { TimeProps } from "./Time";
