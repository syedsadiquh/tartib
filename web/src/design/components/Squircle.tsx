"use client";

import { useLayoutEffect, useRef, type CSSProperties, type ReactNode } from "react";

/**
 * Squircle clipping (Figma corner smoothing). CSS `border-radius` only draws
 * circular arcs; the Tartib frames use continuous-curvature squircle corners
 * (18px cards, 22px panels, nothing sharp). This wrapper clips its box to a
 * superellipse-cornered rect (exponent 4) sized to the rendered box via
 * ResizeObserver, so the shape stays fluid. The element's own border/shadow
 * are clipped away by `clip-path`, so layer it: an outer squircle filled
 * with the border colour at 1px padding over an inner squircle filled with
 * the surface — see `SquirclePanel` below.
 */
export type SquircleRadii = {
  topLeft: number;
  topRight: number;
  bottomRight: number;
  bottomLeft: number;
};

function toRadii(radius: number | Partial<SquircleRadii>): SquircleRadii {
  if (typeof radius === "number") {
    return { topLeft: radius, topRight: radius, bottomRight: radius, bottomLeft: radius };
  }
  return { topLeft: 0, topRight: 0, bottomRight: 0, bottomLeft: 0, ...radius };
}

function squirclePath(width: number, height: number, radii: SquircleRadii, exponent = 4): string {
  const power = 2 / exponent;
  const clamp = (r: number) => Math.max(0, Math.min(r, width / 2, height / 2));
  const tl = clamp(radii.topLeft);
  const tr = clamp(radii.topRight);
  const br = clamp(radii.bottomRight);
  const bl = clamp(radii.bottomLeft);
  const f = (n: number) => n.toFixed(1);
  // Each corner is a superellipse arc bulging toward its corner point,
  // walked clockwise starting on the top edge. `sin`/`cos` are the powered
  // parametric components for t = 0..90°.
  const arc = (point: (sin: number, cos: number) => [number, number]): string => {
    let pts = "";
    for (let deg = 0; deg <= 90; deg += 9) {
      const rad = (deg * Math.PI) / 180;
      const [x, y] = point(
        Math.pow(Math.abs(Math.sin(rad)), power),
        Math.pow(Math.abs(Math.cos(rad)), power),
      );
      pts += ` L${f(x)} ${f(y)}`;
    }
    return pts;
  };
  return [
    `M${f(tl)} 0`,
    `H${f(width - tr)}`,
    arc((sin, cos) => [width - tr + tr * sin, tr - tr * cos]),
    `V${f(height - br)}`,
    arc((sin, cos) => [width - br + br * cos, height - br + br * sin]),
    `H${f(bl)}`,
    arc((sin, cos) => [bl - bl * sin, height - bl + bl * cos]),
    `V${f(tl)}`,
    arc((sin, cos) => [tl - tl * cos, tl - tl * sin]),
    "Z",
  ].join("");
}

export function Squircle({
  radius = 22,
  className,
  style,
  children,
}: {
  radius?: number | Partial<SquircleRadii>;
  className?: string;
  style?: CSSProperties;
  children?: ReactNode;
}) {
  const ref = useRef<HTMLDivElement | null>(null);
  const radiiKey = JSON.stringify(toRadii(radius));

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const radii = JSON.parse(radiiKey) as SquircleRadii;
    const apply = () => {
      const { width, height } = el.getBoundingClientRect();
      if (width > 0 && height > 0) {
        el.style.clipPath = `path("${squirclePath(width, height, radii)}")`;
      }
    };
    apply();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(apply);
    observer.observe(el);
    return () => observer.disconnect();
  }, [radiiKey]);

  return (
    <div ref={ref} className={className} style={style}>
      {children}
    </div>
  );
}

const SHADOW_CARD = "drop-shadow(0 4px 18px -4px rgb(0 0 0 / 0.28))";
const SHADOW_SOFT = "drop-shadow(0 8px 30px -8px rgb(0 0 0 / 0.28))";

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
  radius?: number | Partial<SquircleRadii>;
  /** Layout-column panels in the frames carry no shadow (depth is layering);
   *  floating surfaces (drawers, sheets) pass the default card shadow, or
   *  `"soft"` for the wider dialog shadow. */
  shadow?: boolean | "soft";
  className?: string;
  style?: CSSProperties;
  children?: ReactNode;
  label?: string;
}) {
  const outer = toRadii(radius);
  const inner: SquircleRadii = {
    topLeft: Math.max(0, outer.topLeft - 1),
    topRight: Math.max(0, outer.topRight - 1),
    bottomRight: Math.max(0, outer.bottomRight - 1),
    bottomLeft: Math.max(0, outer.bottomLeft - 1),
  };
  return (
    <div
      aria-label={label}
      className={className}
      style={{
        ...(shadow === true
          ? { filter: SHADOW_CARD }
          : shadow === "soft"
            ? { filter: SHADOW_SOFT }
            : {}),
        ...style,
      }}
    >
      <Squircle radius={outer} className="h-full bg-hairline p-px">
        <Squircle radius={inner} className="flex h-full min-h-0 flex-col bg-surface-1">
          {children}
        </Squircle>
      </Squircle>
    </div>
  );
}
