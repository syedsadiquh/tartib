"use client";

import { useLayoutEffect, useRef, type CSSProperties, type ReactNode } from "react";

/**
 * Squircle clipping (Figma corner smoothing). CSS `border-radius` only draws
 * circular arcs; the Tartib frames use continuous-curvature squircle corners.
 * This wrapper clips its box to a superellipse-cornered rect (exponent 4)
 * sized to the rendered box via ResizeObserver, so the shape stays fluid.
 * The element's own border/shadow are clipped away by `clip-path`, so layer
 * it: an outer squircle filled with the border colour at 1px padding over an
 * inner squircle filled with the surface — see `SquirclePanel` below.
 */
function squirclePath(width: number, height: number, radius: number, exponent = 4): string {
  const r = Math.max(0, Math.min(radius, width / 2, height / 2));
  const power = 2 / exponent;
  const corner = (cx: number, cy: number, flipX: boolean, flipY: boolean): string => {
    let pts = "";
    for (let deg = 0; deg <= 90; deg += 9) {
      const rad = (deg * Math.PI) / 180;
      const dx = r * Math.pow(Math.abs(Math.cos(rad)), power);
      const dy = r * Math.pow(Math.abs(Math.sin(rad)), power);
      const x = cx + (flipX ? dx : -dx);
      const y = cy + (flipY ? dy : -dy);
      pts += ` L${x.toFixed(1)} ${y.toFixed(1)}`;
    }
    return pts;
  };
  // Start at top-left arc end (r, 0), walk clockwise.
  return [
    `M${r} 0`,
    `H${(width - r).toFixed(1)}`,
    corner(width - r, r, true, false),
    `V${(height - r).toFixed(1)}`,
    corner(width - r, height - r, true, true),
    `H${r}`,
    corner(r, height - r, false, true),
    `V${r}`,
    corner(r, r, false, false),
    "Z",
  ].join("");
}

export function Squircle({
  radius = 22,
  className,
  style,
  children,
}: {
  radius?: number;
  className?: string;
  style?: CSSProperties;
  children?: ReactNode;
}) {
  const ref = useRef<HTMLDivElement | null>(null);

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const apply = () => {
      const { width, height } = el.getBoundingClientRect();
      if (width > 0 && height > 0) {
        el.style.clipPath = `path("${squirclePath(width, height, radius)}")`;
      }
    };
    apply();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(apply);
    observer.observe(el);
    return () => observer.disconnect();
  }, [radius]);

  return (
    <div ref={ref} className={className} style={style}>
      {children}
    </div>
  );
}

/**
 * A squircle panel with a hairline border and the sheet's soft shadow:
 * the shadow must come from `drop-shadow` on the wrapper, because
 * `clip-path` would clip a `box-shadow` away.
 */
export function SquirclePanel({
  radius = 22,
  shadow = true,
  className,
  style,
  children,
  label,
}: {
  radius?: number;
  /** Layout-column panels in the frames carry no shadow (depth is layering);
   *  floating surfaces (drawers, sheets) pass the default soft shadow. */
  shadow?: boolean;
  className?: string;
  style?: CSSProperties;
  children?: ReactNode;
  label?: string;
}) {
  return (
    <div
      aria-label={label}
      className={className}
      style={{
        ...(shadow ? { filter: "drop-shadow(0 4px 18px -4px rgb(0 0 0 / 0.28))" } : {}),
        ...style,
      }}
    >
      <Squircle radius={radius} className="h-full bg-hairline p-px">
        <Squircle
          radius={Math.max(0, radius - 1)}
          className="flex h-full min-h-0 flex-col bg-surface-1"
        >
          {children}
        </Squircle>
      </Squircle>
    </div>
  );
}
