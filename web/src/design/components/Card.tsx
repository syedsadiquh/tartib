import type { CSSProperties, ElementType, ReactNode } from "react";
import { cn } from "@/lib/cn";

/**
 * Content containers from plan 07 §2 — `Card`, `Section`, `Stat`.
 *
 * All three are surfaces, not behaviour: no state, no hooks, so they render
 * inside a server component as happily as inside a client one.
 */

export type CardProps = {
  children: ReactNode;
  /** Screen-reader heading when the card carries a title; visually hidden. */
  title?: string;
  as?: ElementType;
  className?: string;
};

export function Card({ children, title, as: Tag = "div", className }: CardProps) {
  return (
    <Tag
      data-testid="card"
      className={cn("rounded-card border border-hairline bg-surface-1 p-4 shadow-card", className)}
    >
      {title ? <h2 className="mb-2 text-title-sm text-ink">{title}</h2> : null}
      {children}
    </Tag>
  );
}

export type SectionProps = {
  title: string;
  /** Right-aligned control — a "See all", a filter, a count. */
  action?: ReactNode;
  children: ReactNode;
  className?: string;
};

export function Section({ title, action, children, className }: SectionProps) {
  return (
    <section data-testid="section" className={cn("flex flex-col gap-2", className)}>
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-headline-md text-ink">{title}</h2>
        {action}
      </div>
      {children}
    </section>
  );
}

export type StatProps = {
  label: string;
  /** Pre-formatted: the caller owns the unit (mono makes the number tabular). */
  value: string;
  hint?: string;
  className?: string;
  valueClassName?: string;
  valueStyle?: CSSProperties;
};

export function Stat({ label, value, hint, className, valueClassName, valueStyle }: StatProps) {
  return (
    <div
      data-testid="stat"
      className={cn(
        "rounded-panel border border-hairline bg-surface-1 px-5 py-4 shadow-card",
        className,
      )}
    >
      <div className="text-label-sm font-semibold uppercase tracking-[0.6px] text-muted">
        {label}
      </div>
      <div
        style={valueStyle}
        className={cn(
          "mt-1 font-mono text-mono-lg font-semibold tabular-nums",
          valueClassName ?? "text-ink",
        )}
      >
        {value}
      </div>
      {hint ? <div className="mt-0.5 text-body-sm text-muted">{hint}</div> : null}
    </div>
  );
}
