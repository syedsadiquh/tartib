"use client";

import * as ContextMenuPrimitive from "@radix-ui/react-context-menu";
import * as DropdownMenuPrimitive from "@radix-ui/react-dropdown-menu";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";
import { Kbd } from "./Kbd";

/**
 * DropdownMenu and ContextMenu (plan 07 §2). Two Radix primitives, one look:
 * the same rows, shortcuts and separators, so "Skip until tomorrow" reads the
 * same whether it was reached from a ⋯ button or a right-click.
 *
 * On a phone the context menu is reached through `LongPress` rather than a
 * right-click; that wrapper lives with the interaction primitives.
 */

const CONTENT =
  "z-50 min-w-52 rounded-card border border-hairline bg-surface-2 p-1 text-ink shadow-soft";
const ITEM =
  "flex cursor-default select-none items-center justify-between gap-3 rounded-sm px-2 py-1.5 text-body-md outline-none " +
  "data-[highlighted]:bg-surface-3 data-[disabled]:pointer-events-none data-[disabled]:opacity-50";
const LABEL = "px-2 py-1 text-label-sm font-semibold uppercase tracking-[0.6px] text-muted";
const SEPARATOR = "my-1 h-px bg-hairline";

export type MenuItemProps = {
  label: string;
  /** Right-aligned hint, e.g. `↵` or `⌥↵`. */
  shortcut?: string;
  icon?: ReactNode;
  destructive?: boolean;
  disabled?: boolean;
  onSelect?: () => void;
};

function ItemBody({ label, shortcut, icon }: Pick<MenuItemProps, "label" | "shortcut" | "icon">) {
  return (
    <>
      <span className="flex items-center gap-2">
        {icon}
        {label}
      </span>
      {shortcut ? <Kbd>{shortcut}</Kbd> : null}
    </>
  );
}

export function DropdownMenu({
  trigger,
  children,
  container,
}: {
  trigger: ReactNode;
  children: ReactNode;
  container?: HTMLElement | null;
}) {
  return (
    <DropdownMenuPrimitive.Root>
      <DropdownMenuPrimitive.Trigger asChild>{trigger}</DropdownMenuPrimitive.Trigger>
      <DropdownMenuPrimitive.Portal container={container ?? undefined}>
        <DropdownMenuPrimitive.Content
          data-testid="dropdown-menu"
          sideOffset={6}
          align="end"
          className={CONTENT}
        >
          {children}
        </DropdownMenuPrimitive.Content>
      </DropdownMenuPrimitive.Portal>
    </DropdownMenuPrimitive.Root>
  );
}

export function DropdownMenuItem({ label, shortcut, icon, destructive, ...rest }: MenuItemProps) {
  return (
    <DropdownMenuPrimitive.Item
      className={cn(ITEM, destructive && "text-error")}
      onSelect={rest.onSelect}
      disabled={rest.disabled}
    >
      <ItemBody label={label} shortcut={shortcut} icon={icon} />
    </DropdownMenuPrimitive.Item>
  );
}

export function DropdownMenuSeparator() {
  return <DropdownMenuPrimitive.Separator className={SEPARATOR} />;
}

export function DropdownMenuLabel({ children }: { children: ReactNode }) {
  return <DropdownMenuPrimitive.Label className={LABEL}>{children}</DropdownMenuPrimitive.Label>;
}

export function ContextMenu({
  trigger,
  children,
  container,
}: {
  trigger: ReactNode;
  children: ReactNode;
  container?: HTMLElement | null;
}) {
  return (
    <ContextMenuPrimitive.Root>
      <ContextMenuPrimitive.Trigger asChild>{trigger}</ContextMenuPrimitive.Trigger>
      <ContextMenuPrimitive.Portal container={container ?? undefined}>
        <ContextMenuPrimitive.Content data-testid="context-menu" className={CONTENT}>
          {children}
        </ContextMenuPrimitive.Content>
      </ContextMenuPrimitive.Portal>
    </ContextMenuPrimitive.Root>
  );
}

export function ContextMenuItem({ label, shortcut, icon, destructive, ...rest }: MenuItemProps) {
  return (
    <ContextMenuPrimitive.Item
      className={cn(ITEM, destructive && "text-error")}
      onSelect={rest.onSelect}
      disabled={rest.disabled}
    >
      <ItemBody label={label} shortcut={shortcut} icon={icon} />
    </ContextMenuPrimitive.Item>
  );
}

export function ContextMenuSeparator() {
  return <ContextMenuPrimitive.Separator className={SEPARATOR} />;
}

export function ContextMenuLabel({ children }: { children: ReactNode }) {
  return <ContextMenuPrimitive.Label className={LABEL}>{children}</ContextMenuPrimitive.Label>;
}
