import { describe, expect, it } from "vitest";
import {
  comboOf,
  formatCombo,
  isPrefix,
  isTypingTarget,
  matchShortcut,
  SHORTCUTS,
} from "./shortcuts";

/**
 * The shortcut table and its matcher (WEB-03). Pure, so these assertions are
 * about the bindings themselves rather than about a rendered shell.
 */

const key = (k: string, mods: Partial<KeyboardEvent> = {}) =>
  comboOf({ key: k, metaKey: false, ctrlKey: false, altKey: false, ...mods } as KeyboardEvent);

describe("comboOf", () => {
  it("folds ⌘ and Ctrl into mod", () => {
    expect(key("k", { metaKey: true })).toEqual(["mod", "k"]);
    expect(key("k", { ctrlKey: true })).toEqual(["mod", "k"]);
    expect(key("k")).toEqual(["k"]);
  });

  it("ignores Shift, so ? is reachable", () => {
    // "?" is Shift+/ on a US layout; folding Shift in would make the help key
    // unreachable on the keyboard it was designed for.
    expect(key("?", { shiftKey: true } as Partial<KeyboardEvent>)).toEqual(["?"]);
  });
});

describe("matchShortcut", () => {
  it("matches the global bindings", () => {
    expect(matchShortcut(["mod", "k"])).toBe("palette");
    expect(matchShortcut(["mod", "n"])).toBe("capture");
    expect(matchShortcut(["c"])).toBe("capture");
    expect(matchShortcut(["mod", "r"])).toBe("review");
    expect(matchShortcut(["r"])).toBe("review");
    expect(matchShortcut(["?"])).toBe("help");
  });

  it("matches the two-key sequences", () => {
    expect(matchShortcut(["g", "t"])).toBe("goto:today");
    expect(matchShortcut(["g", "w"])).toBe("goto:week");
    expect(matchShortcut(["g", "k"])).toBe("goto:tasks");
    expect(matchShortcut(["g", "h"])).toBe("goto:habits");
    expect(matchShortcut(["g", "p"])).toBe("goto:prayers");
  });

  it("returns null for a key nothing is bound to", () => {
    expect(matchShortcut(["z"])).toBeNull();
    expect(matchShortcut(["mod", "q"])).toBeNull();
  });
});

describe("isPrefix", () => {
  it("holds a half-typed sequence open", () => {
    expect(isPrefix(["g"])).toBe(true);
    expect(isPrefix(["g", "t"])).toBe(false);
    expect(isPrefix(["x"])).toBe(false);
  });
});

describe("isTypingTarget", () => {
  it("refuses bare keys inside fields", () => {
    expect(isTypingTarget(document.createElement("input"))).toBe(true);
    expect(isTypingTarget(document.createElement("textarea"))).toBe(true);
    expect(isTypingTarget(document.createElement("div"))).toBe(false);
    expect(isTypingTarget(null)).toBe(false);
  });
});

describe("the table", () => {
  it("gives every shortcut a unique id and at least one combo", () => {
    const ids = SHORTCUTS.map((shortcut) => shortcut.id);
    expect(new Set(ids).size).toBe(ids.length);
    for (const shortcut of SHORTCUTS) expect(shortcut.combos.length).toBeGreaterThan(0);
  });

  it("formats combos for both keyboards", () => {
    expect(formatCombo(["mod", "k"], true)).toBe("⌘K");
    expect(formatCombo(["mod", "k"], false)).toBe("Ctrl+K");
    expect(formatCombo(["g", "t"], true)).toBe("GT");
  });
});
