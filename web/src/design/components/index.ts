/**
 * The component library (plan 07 §2). Import from `@/design/components` — the
 * barrel keeps a screen's import list to one line and is the one place a new
 * component gets announced.
 *
 * Slices 1–2: the interactive primitives, the time and duration formatters, the
 * surfaces and the loading/empty/error states. Overlays, form controls and the
 * remaining interaction primitives (Sheet, Drawer, Popover, menus, LongPress,
 * Toast…) follow in the next slice of the same package.
 */

export { Badge } from "./Badge";
export type { BadgeProps, BadgeTone } from "./Badge";
export { Button } from "./Button";
export type { ButtonProps, ButtonSize, ButtonVariant } from "./Button";
export { ConfirmDialog } from "./ConfirmDialog";
export type { ConfirmDialogProps } from "./ConfirmDialog";
export { Drawer } from "./Drawer";
export type { DrawerProps } from "./Drawer";
export { Sheet, DRAG_CLOSE_PX } from "./Sheet";
export type { SheetProps, SheetSide } from "./Sheet";
export { Card, Section, Stat } from "./Card";
export type { CardProps, SectionProps, StatProps } from "./Card";
export { Squircle, SquirclePanel } from "./Squircle";
export type { SquircleRadii } from "./Squircle";
export { Checkbox } from "./Checkbox";
export type { CheckboxProps } from "./Checkbox";
export { Chip } from "./Chip";
export type { ChipProps, ChipVariant } from "./Chip";
export { Combobox } from "./Combobox";
export type { ComboboxOption, ComboboxProps } from "./Combobox";
export { DateInput } from "./DateInput";
export type { DateInputProps } from "./DateInput";
export { LongPress } from "./LongPress";
export type { LongPressProps } from "./LongPress";
export { NumberStepper } from "./NumberStepper";
export type { NumberStepperProps } from "./NumberStepper";
export { Select } from "./Select";
export type { SelectOption, SelectProps } from "./Select";
export { SegmentedProgress } from "./SegmentedProgress";
export type { ProgressSegment, SegmentedProgressProps } from "./SegmentedProgress";
export { StreakDots } from "./StreakDots";
export type { StreakDay, StreakDotsProps, StreakState } from "./StreakDots";
export { Switch } from "./Switch";
export type { SwitchProps } from "./Switch";
export { TimeInput } from "./TimeInput";
export type { TimeInputProps } from "./TimeInput";
export { Toaster } from "./Toaster";
export { Duration, formatDuration } from "./Duration";
export type { DurationProps } from "./Duration";
export { IconButton } from "./IconButton";
export type { IconButtonProps, IconButtonSize, IconButtonVariant } from "./IconButton";
export { Kbd } from "./Kbd";
export {
  ContextMenu,
  ContextMenuItem,
  ContextMenuLabel,
  ContextMenuSeparator,
  DropdownMenu,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
} from "./Menu";
export type { MenuItemProps } from "./Menu";
export { Popover } from "./Popover";
export type { PopoverProps } from "./Popover";
export { Marker, MarkerAI, MarkerAuto } from "./Marker";
export type { AttributionMarkerProps, MarkerProps } from "./Marker";
export { EmptyState, ErrorState, Skeleton } from "./States";
export type { EmptyStateProps, ErrorStateProps, SkeletonProps } from "./States";
export { formatTime, Time } from "./Time";
export type { TimeProps } from "./Time";
