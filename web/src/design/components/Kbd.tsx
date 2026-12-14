import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

/**
 * A keyboard hint (`⌘K`, `g t`). Rendered as a real `<kbd>` so assistive tech
 * announces it as a key rather than as text the user should read literally.
 */
export function Kbd({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <kbd
      data-testid="kbd"
      className={cn(
        "inline-flex min-w-5 items-center justify-center rounded-sm border border-hairline",
        "bg-surface-2 px-1.5 py-0.5 font-mono text-mono-sm font-medium text-muted",
        className,
      )}
    >
      {children}
    </kbd>
  );
}
