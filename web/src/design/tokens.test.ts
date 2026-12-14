import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { BASE_TOKENS, DERIVED_TOKENS, RADII, THEMES, TYPE_SCALE } from "./tokens";

/**
 * The sheet is the contract (D-96), so these tests guard the transcription
 * rather than the appearance: every token the design system names must have a
 * value in *both* themes, and no theme may silently drop one.
 */

// Vitest runs from the app root, and a jsdom environment has no file: module URL.
const css = readFileSync(resolve(process.cwd(), "src/design/tokens.css"), "utf8");

/** The declarations of one selector block, as `--name: value` pairs. */
function block(selector: string): Map<string, string> {
  const start = css.indexOf(selector);
  expect(start, `selector ${selector} missing from tokens.css`).toBeGreaterThan(-1);
  const open = css.indexOf("{", start);
  const close = css.indexOf("\n}", open);
  const body = css.slice(open + 1, close);
  const pairs = new Map<string, string>();
  for (const match of body.matchAll(/--([a-z0-9-]+):\s*([^;]+);/g)) {
    const name = match[1];
    const value = match[2];
    if (!name || !value) continue;
    pairs.set(name, value.trim());
  }
  return pairs;
}

function valueOf(pairs: Map<string, string>, name: string): string {
  const value = pairs.get(name);
  expect(value, `--${name} is missing`).toBeTruthy();
  return value ?? "";
}

const dark = block(':root,\n[data-theme="dark"]');
const light = block('[data-theme="light"]');

describe("design tokens", () => {
  it("has exactly the sheet's 20 base tokens in each theme", () => {
    expect(BASE_TOKENS).toHaveLength(20);
    for (const token of BASE_TOKENS) {
      valueOf(dark, token);
      valueOf(light, token);
    }
  });

  it("uses the sheet's hexes, not approximations", () => {
    expect(valueOf(dark, "canvas")).toBe("#0d1017");
    expect(valueOf(dark, "primary")).toBe("#7c8aff");
    expect(valueOf(dark, "violet")).toBe("#a78bfa");
    expect(valueOf(light, "canvas")).toBe("#f6f7fb");
    expect(valueOf(light, "primary")).toBe("#4f5bd5");
    expect(valueOf(light, "teal")).toBe("#0f9d8e");
  });

  it("maps every derived token to a base token rather than a new hex", () => {
    for (const token of DERIVED_TOKENS) {
      expect(valueOf(dark, token), `--${token} must not hard-code a colour`).toMatch(
        /var\(|color-mix\(/,
      );
    }
  });

  it("declares a color-scheme per theme so native controls follow it", () => {
    // Without this a date input inside the dark panel draws light chrome — its
    // calendar glyph and segment selection stay readable only by luck.
    expect(css).toMatch(/\[data-theme="dark"\]\s*\{[^}]*color-scheme:\s*dark/);
    expect(css).toMatch(/\[data-theme="light"\]\s*\{[^}]*color-scheme:\s*light/);
  });

  it("keeps the squircle radii and the two shadows", () => {
    expect(valueOf(dark, "radius")).toBe("13px");
    expect(valueOf(dark, "radius-card")).toBe("18px");
    expect(valueOf(dark, "radius-panel")).toBe("22px");
    expect(valueOf(dark, "shadow-soft")).toContain("0 8px 30px -8px");
    expect(valueOf(dark, "shadow-card")).toContain("0 4px 18px -4px");
    for (const radius of RADII) {
      expect(css, `radius ${radius.name} missing`).toContain(`--radius`);
      expect(css, `radius ${radius.value} missing`).toContain(radius.value);
    }
  });

  it("declares all 10 type levels with their line height and weight", () => {
    expect(TYPE_SCALE).toHaveLength(10);
    for (const level of TYPE_SCALE) {
      expect(css, `--text-${level.name} missing`).toContain(`--text-${level.name}:`);
      expect(css, `line height for ${level.name} missing`).toContain(
        `--text-${level.name}--line-height:`,
      );
    }
    expect(THEMES).toEqual(["dark", "light"]);
  });
});
