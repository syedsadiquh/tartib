"use client";

import type { ReactNode } from "react";
import { AlertTriangle, Inbox } from "lucide-react";
import { cn } from "@/lib/cn";
import { Button } from "./Button";

/**
 * The three "there is nothing to show" states from plan 07 §2.
 *
 * Skeletons, never spinners, for lists and timelines (§0.1): a spinner tells the
 * reader to wait, a skeleton tells them what is coming. `ErrorState` always
 * offers a retry, because the alternative — a red box with no way forward — is
 * what makes people reload the whole page.
 */

export type SkeletonProps = {
  /** Number of stacked lines. */
  lines?: number;
  className?: string;
};

export function Skeleton({ lines = 1, className }: SkeletonProps) {
  return (
    <div data-testid="skeleton" aria-hidden className={cn("flex flex-col gap-2", className)}>
      {Array.from({ length: lines }, (_, index) => (
        <div
          key={index}
          className="h-4 animate-pulse rounded-sm bg-surface-2"
          // The last line of a paragraph is short — a full-width block reads as
          // a table row, not as text still loading.
          style={index === lines - 1 && lines > 1 ? { width: "60%" } : undefined}
        />
      ))}
    </div>
  );
}

export type EmptyStateProps = {
  title: string;
  body?: string;
  action?: ReactNode;
  icon?: ReactNode;
  className?: string;
};

export function EmptyState({ title, body, action, icon, className }: EmptyStateProps) {
  return (
    <div
      data-testid="empty-state"
      className={cn(
        "flex flex-col items-center gap-2 rounded-card border border-dashed border-hairline px-6 py-8 text-center",
        className,
      )}
    >
      <span aria-hidden className="text-muted">
        {icon ?? <Inbox className="size-5" />}
      </span>
      <p className="text-title-sm text-ink">{title}</p>
      {body ? <p className="max-w-prose text-body-sm text-muted">{body}</p> : null}
      {action ? <div className="mt-1">{action}</div> : null}
    </div>
  );
}

export type ErrorStateProps = {
  /** Defaults to a sentence that does not blame the reader. */
  title?: string;
  message: string;
  onRetry?: () => void;
  retryLabel?: string;
  className?: string;
};

export function ErrorState({
  title = "Something went wrong",
  message,
  onRetry,
  retryLabel = "Try again",
  className,
}: ErrorStateProps) {
  return (
    <div
      role="alert"
      data-testid="error-state"
      className={cn(
        "flex flex-col items-start gap-2 rounded-card border border-hairline bg-surface-1 px-4 py-3",
        className,
      )}
    >
      <p className="flex items-center gap-2 text-title-sm text-ink">
        <AlertTriangle aria-hidden className="size-4 text-error" />
        {title}
      </p>
      <p className="text-body-sm text-muted">{message}</p>
      {onRetry ? (
        <Button size="sm" variant="secondary" onClick={onRetry}>
          {retryLabel}
        </Button>
      ) : null}
    </div>
  );
}
