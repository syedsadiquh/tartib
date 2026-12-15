import { describe, expect, it } from "vitest";
import { squirclePath, type Radii } from "./Surface";

/**
 * The squircle path is the one piece of the design system that is geometry
 * rather than tokens, so it is asserted numerically. The bug it exists to
 * catch: sweeping a corner arc the wrong way replaces the edge segment with a
 * diagonal chord — a self-intersecting loop that a rounded-rect outline still
 * fills, so it survives a screenshot as a "slightly odd" corner.
 */

const ALL_22: Radii = { topLeft: 22, topRight: 22, bottomRight: 22, bottomLeft: 22 };

type Point = [number, number];

/** Every coordinate pair the path draws, in order, including the `M`. */
function points(path: string): Point[] {
  return Array.from(path.matchAll(/([ML])\s*(-?[\d.]+)\s+(-?[\d.]+)/g)).map((m) => [
    Number(m[2]),
    Number(m[3]),
  ]);
}

describe("squirclePath", () => {
  const width = 320;
  const height = 200;
  const pts = points(squirclePath(width, height, ALL_22));

  it("starts and ends on the same edge point, so the shape closes cleanly", () => {
    const first = pts[0] as Point;
    const last = pts[pts.length - 1] as Point;
    expect(first).toEqual([22, 0]);
    // The closing corner arc comes back to the start point on the top edge.
    expect(last[0]).toBeCloseTo(22, 1);
    expect(last[1]).toBeCloseTo(0, 1);
  });

  it("walks the edges straight and the corners in small steps", () => {
    // Any long segment must be an axis-aligned edge. A backwards corner walks
    // from one edge to the other in a single hop of ~r·√2 — 31px at r=22 — which
    // is neither, so it fails here.
    for (let i = 1; i < pts.length; i += 1) {
      const [x0, y0] = pts[i - 1] as Point;
      const [x1, y1] = pts[i] as Point;
      const dx = Math.abs(x1 - x0);
      const dy = Math.abs(y1 - y0);
      const step = Math.hypot(dx, dy);
      if (step <= 6) continue;
      expect(dx < 0.01 || dy < 0.01, `segment ${i} is a diagonal of ${step.toFixed(1)}px`).toBe(
        true,
      );
    }
  });

  it("stays inside the box and touches all four edges", () => {
    const xs = pts.map((p) => p[0]);
    const ys = pts.map((p) => p[1]);
    expect(Math.min(...xs)).toBeCloseTo(0, 1);
    expect(Math.max(...xs)).toBeCloseTo(width, 1);
    expect(Math.min(...ys)).toBeCloseTo(0, 1);
    expect(Math.max(...ys)).toBeCloseTo(height, 1);
  });

  it("bulges fuller than a circular corner", () => {
    // The top-right corner's closest approach to (width, 0) says how full the
    // curve is: a circular arc of radius r stays 0.293r away from the corner
    // point, a superellipse of exponent 4 about 0.16r. Anything at or above
    // the circular figure means the smoothing has been lost.
    const cornerDistance = Math.min(...pts.map(([x, y]) => Math.hypot(width - x, y)));
    expect(cornerDistance).toBeLessThan(22 * 0.25);
    expect(cornerDistance).toBeGreaterThan(0);
  });

  it("keeps only the corners a per-corner radius asks for", () => {
    // A bottom sheet rounds its top corners and squares its bottom ones, so the
    // bottom edge must run straight into both bottom corners.
    const path = squirclePath(width, height, {
      topLeft: 22,
      topRight: 22,
      bottomRight: 0,
      bottomLeft: 0,
    });
    const nearBottom = points(path).filter(([, y]) => y > height - 1);
    for (const [x] of nearBottom) {
      expect(x === 0 || x === width, `bottom edge point at x=${x} is off the edge`).toBe(true);
    }
    expect(nearBottom.length).toBeGreaterThan(1);
  });

  it("clamps a radius larger than half the box", () => {
    const path = squirclePath(40, 40, {
      topLeft: 60,
      topRight: 60,
      bottomRight: 60,
      bottomLeft: 60,
    });
    for (const [x, y] of points(path)) {
      expect(x).toBeGreaterThanOrEqual(-0.01);
      expect(x).toBeLessThanOrEqual(40.01);
      expect(y).toBeGreaterThanOrEqual(-0.01);
      expect(y).toBeLessThanOrEqual(40.01);
    }
  });
});
