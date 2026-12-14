"use client";

import * as Tooltip from "@radix-ui/react-tooltip";
import { cn } from "@/lib/cn";
import { formatTime } from "./Time";

/**
 * AGT-7 attribution markers: a tiny pill that says whether a value came from the
 * agent (`AI`) or from an automatic rule (`AUTO`), with the token it was built
 * from and when, in the tooltip. The pill alone is not the explanation — a
 * reviewer must be able to answer "why is this here" without leaving the screen.
 */

type MarkerKind = "ai" | "auto";

const KIND: Record<MarkerKind, { label: string; token: `--${string}`; name: string }> = {
  ai: { label: "AI", token: "--ai", name: "agent" },
  auto: { label: "AUTO", token: "--auto", name: "automatic rule" },
};

export type MarkerProps = {
  kind: MarkerKind;
  /** The rule or model that produced the value, e.g. `plan.overload_flag`. */
  tokenName: string;
  /** ISO timestamp the value was produced at. */
  at: string;
  /** Settings timezone — the marker shows wall-clock time, not the device's. */
  timeZone: string;
  className?: string;
};

export function Marker({ kind, tokenName, at, timeZone, className }: MarkerProps) {
  const meta = KIND[kind];
  const detail = `${meta.name} · ${tokenName} · ${formatTime(at, timeZone)}`;

  return (
    <Tooltip.Provider delayDuration={150}>
      <Tooltip.Root>
        <Tooltip.Trigger asChild>
          <span
            data-testid={`marker-${kind}`}
            aria-label={detail}
            tabIndex={0}
            className={cn(
              "inline-flex cursor-default items-center rounded-full px-1.5 py-px",
              "text-label-sm font-semibold uppercase tracking-[0.6px]",
              "focus-visible:ring-2 focus-visible:ring-primary/40 focus-visible:outline-none",
              className,
            )}
            style={{
              color: `var(${meta.token})`,
              background: `color-mix(in srgb, var(${meta.token}) 16%, transparent)`,
            }}
          >
            {meta.label}
          </span>
        </Tooltip.Trigger>
        <Tooltip.Portal>
          <Tooltip.Content
            sideOffset={6}
            className="z-50 rounded-sm border border-hairline bg-surface-2 px-2 py-1 text-body-sm text-ink shadow-soft"
          >
            {detail}
          </Tooltip.Content>
        </Tooltip.Portal>
      </Tooltip.Root>
    </Tooltip.Provider>
  );
}

export type AttributionMarkerProps = Omit<MarkerProps, "kind">;

export function MarkerAI(props: AttributionMarkerProps) {
  return <Marker kind="ai" {...props} />;
}

export function MarkerAuto(props: AttributionMarkerProps) {
  return <Marker kind="auto" {...props} />;
}
