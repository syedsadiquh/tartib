"use client";

import { useLayoutEffect, useRef, type CSSProperties, type ReactNode } from "react";
import { cn } from "@/lib/cn";

/**
 * Surface primitives — the frames' panels, cards and sheets, drawn as squircles.
 *
 * Tartib's shapes are continuous-curvature squircles, not circular arcs: a
 * panel transcribed at the frame's 22px radius with `border-radius` reads
 * visibly sharper at the corner than the design. CSS has no corner smoothing,
 * so these boxes are clipped to a superellipse (exponent 4) generated at the
 * element's rendered size.
 *
 * Two consequences shape the API:
 *  - `clip-path` cuts the element's own border *and* box-shadow, so a panel is
 *    two nested squircles (a hairline-filled outer at 1px padding over a
 *    surface-filled inner) and any shadow is a `drop-shadow` on the wrapper,
 *    which follows the clipped alpha shape.
 *  - the clip is applied after layout (`ResizeObserver`), so the box must be
 *    measured, never assumed. jsdom has no `ResizeObserver`: there the element
 *    renders unclipped rather than crashing.
 *
 * Scope: surfaces only — panels, cards, sheets, drawers, dialogs. Small
 * controls (buttons, inputs, chips, pills, timeline blocks) keep their radius
 * tokens: Figma stores smoothing 0 there, the difference is invisible at 13px,
 * and a clip-path would eat their focus rings.
 */
export type Radii = {
  topLeft: number;
  topRight: number;
  bottomRight: number;
  bottomLeft: number;
};

function toRadii(radius: number | Partial<Radii>): Radii {
  if (typeof radius === "number") {
    return { topLeft: radius, topRight: radius, bottomRight: radius, bottomLeft: radius };
  }
  return { topLeft: 0, topRight: 0, bottomRight: 0, bottomLeft: 0, ...radius };
}

/** Degrees between samples along one corner arc. Small enough that the
 *  polyline reads as a curve at 1x, still ~30 points per corner at most. */
const ARC_STEP_DEG = 3;

/**
 * A rounded rect whose corners are superellipse quadrants of exponent `n`.
 *
 * For a corner with an outward direction (sx, sy) and its arc centre at
 * (ax, ay), the quadrant is
 *   P(φ) = (ax + sx·r·cos^p φ, ay + sy·r·sin^p φ),  p = 2/n
 * so φ=0 sits on the horizontal edge and φ=π/2 on the vertical one. Each
 * corner is swept in the direction that keeps the path clockwise — the
 * earlier implementation swept some corners backwards, which replaced the edge
 * segment with a chord and produced the flattened, pinched corner.
 */
export function squirclePath(width: number, height: number, radii: Radii, exponent = 4): string {
  const power = 2 / exponent;
  const clamp = (r: number) => Math.max(0, Math.min(r, width / 2, height / 2));
  const tl = clamp(radii.topLeft);
  const tr = clamp(radii.topRight);
  const br = clamp(radii.bottomRight);
  const bl = clamp(radii.bottomLeft);
  const f = (n: number) => n.toFixed(2);

  const arc = (
    ax: number,
    ay: number,
    r: number,
    sx: 1 | -1,
    sy: 1 | -1,
    fromDeg: number,
    toDeg: number,
  ): string => {
    const steps = Math.max(2, Math.round(Math.abs(toDeg - fromDeg) / ARC_STEP_DEG));
    let out = "";
    for (let i = 1; i <= steps; i += 1) {
      const deg = fromDeg + ((toDeg - fromDeg) * i) / steps;
      const rad = (deg * Math.PI) / 180;
      const x = ax + sx * r * Math.pow(Math.cos(rad), power);
      const y = ay + sy * r * Math.pow(Math.sin(rad), power);
      out += ` L${f(x)} ${f(y)}`;
    }
    return out;
  };

  const start = tl;
  return [
    `M${f(start)} 0`,
    // top edge → top-right corner (φ π/2 → 0, i.e. from the top edge outward)
    `L${f(width - tr)} 0`,
    tr > 0 ? arc(width - tr, tr, tr, 1, -1, 90, 0) : "",
    // right edge → bottom-right corner (φ 0 → π/2, from the right edge down)
    `L${f(width)} ${f(height - br)}`,
    br > 0 ? arc(width - br, height - br, br, 1, 1, 0, 90) : "",
    // bottom edge → bottom-left corner (φ π/2 → 0, from the bottom edge left)
    `L${f(bl)} ${f(height)}`,
    bl > 0 ? arc(bl, height - bl, bl, -1, 1, 90, 0) : "",
    // left edge → top-left corner (φ 0 → π/2, from the left edge up)
    `L0 ${f(tl)}`,
    tl > 0 ? arc(tl, tl, tl, -1, -1, 0, 90) : "",
    "Z",
  ].join("");
}

export function Surface({
  radius = 22,
  className,
  style,
  children,
}: {
  radius?: number | Partial<Radii>;
  className?: string;
  style?: CSSProperties;
  children?: ReactNode;
}) {
  const ref = useRef<HTMLDivElement | null>(null);
  const radiiKey = JSON.stringify(toRadii(radius));

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const radii = JSON.parse(radiiKey) as Radii;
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

/** `drop-shadow()` takes x, y, blur and colour — no spread — so these cannot
 *  reuse the `--shadow-card` box-shadow tokens verbatim. */
const FILTER_CARD = "drop-shadow(0 4px 18px rgb(0 0 0 / 0.22))";
const FILTER_SOFT = "drop-shadow(0 8px 30px rgb(0 0 0 / 0.28))";

/**
 * A panel: surface-1 fill, 1px hairline stroke, squircle corners.
 *
 * `clip-path` erases the element's own border, so the visual box is two nested
 * squircles — a hairline-filled outer at 1px padding over a surface-filled
 * inner. Padding therefore has to go *inside* the clip: `className` lands on
 * the inner surface (padding, flex, gap), `outerClassName` on the wrapper that
 * carries layout and the drop shadow.
 */
export function SurfacePanel({
  radius = 22,
  shadow = "soft",
  tone = "plain",
  className,
  outerClassName,
  style,
  children,
  label,
}: {
  radius?: number | Partial<Radii>;
  /** Every panel in the frames carries one of the two sheet shadows: the wide
   *  soft one on 22px panels (rail, header, day card, context card) and the
   *  tighter card one on 18px tiles. `false` drops it — for a surface sitting
   *  inside another panel, where the outer shadow already reads. */
  shadow?: boolean | "soft";
  /** `danger` is the flagged notice treatment: the error tint over a 30%
   *  stroke, as the Today frame's red card is drawn. */
  tone?: "plain" | "danger";
  /** Applied to the inner surface: padding, flex, gap, typography. */
  className?: string;
  /** Applied to the wrapper: width, grid placement, max-height, shadows. */
  outerClassName?: string;
  style?: CSSProperties;
  children?: ReactNode;
  label?: string;
}) {
  const outer = toRadii(radius);
  const inner: Radii = {
    topLeft: Math.max(0, outer.topLeft - 1),
    topRight: Math.max(0, outer.topRight - 1),
    bottomRight: Math.max(0, outer.bottomRight - 1),
    bottomLeft: Math.max(0, outer.bottomLeft - 1),
  };
  return (
    <div
      aria-label={label}
      className={outerClassName}
      style={{
        ...(shadow === true
          ? { filter: FILTER_CARD }
          : shadow === "soft"
            ? { filter: FILTER_SOFT }
            : {}),
        ...style,
      }}
    >
      <Surface
        radius={outer}
        className={tone === "danger" ? "h-full bg-danger/30 p-px" : "h-full bg-hairline p-px"}
      >
        <Surface
          radius={inner}
          className={cn(
            "flex h-full min-h-0 flex-col",
            tone === "danger" ? "bg-[var(--flag-bg)]" : "bg-surface-1",
            className,
          )}
        >
          {children}
        </Surface>
      </Surface>
    </div>
  );
}
