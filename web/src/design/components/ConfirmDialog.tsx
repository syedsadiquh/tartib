"use client";

import * as Dialog from "@radix-ui/react-dialog";
import { AlertTriangle } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";
import { Button } from "./Button";
import { SquirclePanel } from "./Squircle";

/**
 * ConfirmDialog — one of the two hard confirms in the app (plan 07 §2, §5).
 *
 * The consequence text is passed in verbatim from the API's `consequence` field:
 * the server knows what a delete will remove from Google Calendar and we do not,
 * so paraphrasing it here would be a promise we cannot keep. Built on Dialog
 * rather than AlertDialog because Radix's AlertDialog is not a dependency, and
 * `role="alertdialog"` plus a labelled description is what the semantics need.
 */

export type ConfirmDialogProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  /** Verbatim consequence from the API — never re-worded on the client. */
  consequence: string;
  confirmLabel?: string;
  cancelLabel?: string;
  destructive?: boolean;
  loading?: boolean;
  onConfirm: () => void;
  children?: ReactNode;
};

export function ConfirmDialog({
  open,
  onOpenChange,
  title,
  consequence,
  confirmLabel = "Confirm",
  cancelLabel = "Cancel",
  destructive = true,
  loading = false,
  onConfirm,
  children,
}: ConfirmDialogProps) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-[rgb(0_0_0/0.5)]" />
        <Dialog.Content
          role="alertdialog"
          data-testid="confirm-dialog"
          className={cn(
            "fixed left-1/2 top-1/2 z-50 w-[min(420px,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2",
            "text-ink focus:outline-none",
          )}
        >
          <SquirclePanel radius={22} shadow="soft">
            <div className="p-4">
              <Dialog.Title className="flex items-center gap-2 text-headline-md text-ink">
                <AlertTriangle aria-hidden className="size-4 text-warning" />
                {title}
              </Dialog.Title>

              <Dialog.Description
                data-testid="confirm-consequence"
                className="mt-2 rounded-card border border-hairline bg-surface-2 px-3 py-2 text-body-md text-ink"
              >
                {consequence}
              </Dialog.Description>

              {children ? <div className="mt-3">{children}</div> : null}

              <div className="mt-4 flex items-center justify-end gap-2">
                <Dialog.Close asChild>
                  <Button variant="secondary" size="sm">
                    {cancelLabel}
                  </Button>
                </Dialog.Close>
                <Button
                  variant={destructive ? "danger" : "primary"}
                  size="sm"
                  loading={loading}
                  onClick={onConfirm}
                >
                  {confirmLabel}
                </Button>
              </div>
            </div>
          </SquirclePanel>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
