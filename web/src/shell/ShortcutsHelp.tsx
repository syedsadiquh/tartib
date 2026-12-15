"use client";

import * as Dialog from "@radix-ui/react-dialog";
import { SHORTCUTS, formatCombo } from "./shortcuts";
import { SquirclePanel } from "@/design/components";

/**
 * The `?` help sheet (WEB-03). Lists every binding from the one table the
 * listener reads, so a shortcut cannot exist without being documented.
 */
export function ShortcutsHelp({
  open,
  onOpenChange,
  isMac = true,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  isMac?: boolean;
}) {
  const groups = ["Global", "Go to"] as const;

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-black/50" />
        <Dialog.Content
          data-testid="shortcuts-help"
          className="fixed left-1/2 top-1/2 z-50 w-[min(420px,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2"
        >
          <SquirclePanel radius={22}>
            <div className="p-5">
              <Dialog.Title className="text-title-sm font-semibold">
                Keyboard shortcuts
              </Dialog.Title>
              <Dialog.Description className="mt-1 text-label-sm text-muted">
                Press <kbd className="font-mono">?</kbd> any time to see this list.
              </Dialog.Description>

              <div className="mt-4 flex flex-col gap-4">
                {groups.map((group) => (
                  <section key={group}>
                    <h3 className="mb-1 font-mono text-mono-sm uppercase tracking-wide text-faint">
                      {group}
                    </h3>
                    <ul className="flex flex-col gap-1">
                      {SHORTCUTS.filter((shortcut) => shortcut.group === group).map((shortcut) => (
                        <li key={shortcut.id} className="flex items-center justify-between gap-4">
                          <span className="text-body-sm text-muted">{shortcut.label}</span>
                          <span className="flex gap-1">
                            {shortcut.combos.map((combo, index) => (
                              <kbd
                                key={index}
                                className="rounded-sm border border-hairline bg-surface-2 px-1.5 py-0.5 font-mono text-mono-sm"
                              >
                                {formatCombo(combo, isMac)}
                              </kbd>
                            ))}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </section>
                ))}
              </div>
            </div>
          </SquirclePanel>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
