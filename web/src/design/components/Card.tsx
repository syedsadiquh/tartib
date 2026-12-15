import type { CSSProperties, ElementType, ReactNode } from "react";
import { cn } from "@/lib/cn";
import { SquirclePanel } from "./Squircle";

/**
 * Content containers from plan 07 §2 — `Card`, `Section`, `Stat`.
 *
 * Surfaces render through `SquirclePanel`: the frames' corners are
 * squircles (18px cards, 22px panels), which `border-radius` cannot draw.
 * Layout classes (width, grid placement, `hidden lg:block`, …) stay on the
 * outer element; padding classes move inside the squircle surface.
 */

const PAD_TOKEN = /^(p|px|py|pt|pr|pb|pl)-/;

function splitPadding(className?: string): { pad: string[]; rest: string[] } {
  const tokens = (className ?? "").split(/\s+/).filter(Boolean);
  return {
    pad: tokens.filter((t) => PAD_TOKEN.test(t)),
    rest: tokens.filter((t) => !PAD_TOKEN.test(t)),
  };
}

export type CardProps = {
  children: ReactNode;
  /** Screen-reader heading when the card carries a title; visually hidden. */
  title?: string;
  as?: ElementType;
  className?: string;
};

export function Card({ children, title, as: Tag = "div", className }: CardProps) {
  const { pad, rest } = splitPadding(className);
  return (
    <Tag data-testid="card" className={rest.join(" ") || undefined}>
      <SquirclePanel radius={18} className="h-full">
        <div className={pad.length ? pad.join(" ") : "p-4"}>
          {title ? <h2 className="mb-2 text-title-sm text-ink">{title}</h2> : null}
          {children}
        </div>
      </SquirclePanel>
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
  const { pad, rest } = splitPadding(className);
  return (
    <div data-testid="stat" className={rest.join(" ") || undefined}>
      <SquirclePanel radius={22} className="h-full">
        <div className={pad.length ? pad.join(" ") : "px-5 py-4"}>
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
      </SquirclePanel>
    </div>
  );
}
