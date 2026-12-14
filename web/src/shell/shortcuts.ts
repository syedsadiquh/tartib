/**
 * Global shortcuts (WEB-03, plan 07 §3.2).
 *
 * Pure data plus a matcher, so the bindings can be listed in the `?` help sheet
 * and asserted in tests without a DOM. The hook that listens lives in
 * `useShortcuts.ts`.
 *
 * A combo is a list of modifiers followed by the key: `["mod", "k"]` is ⌘K on a
 * Mac and Ctrl-K elsewhere, `["g", "t"]` is the two-key sequence "g then t".
 * Sequences are why this is a matcher rather than a `keydown` switch: a lone `g`
 * has to be held as a pending prefix instead of firing.
 */

export type ShortcutId =
  | "palette"
  | "capture"
  | "review"
  | "help"
  | "goto:today"
  | "goto:week"
  | "goto:tasks"
  | "goto:habits"
  | "goto:prayers";

export type Shortcut = {
  id: ShortcutId;
  label: string;
  /** Every combo that triggers this action; the first is the one the help sheet shows. */
  combos: readonly (readonly string[])[];
  /** Group in the help sheet. */
  group: "Global" | "Go to";
};

export const SHORTCUTS: readonly Shortcut[] = [
  {
    id: "palette",
    label: "Command palette",
    combos: [["mod", "k"]],
    group: "Global",
  },
  {
    id: "capture",
    label: "Capture",
    combos: [["mod", "n"], ["c"]],
    group: "Global",
  },
  {
    id: "review",
    label: "Review plan",
    combos: [["mod", "r"], ["r"]],
    group: "Global",
  },
  {
    id: "help",
    label: "Keyboard shortcuts",
    combos: [["?"]],
    group: "Global",
  },
  { id: "goto:today", label: "Today", combos: [["g", "t"]], group: "Go to" },
  { id: "goto:week", label: "Week", combos: [["g", "w"]], group: "Go to" },
  { id: "goto:tasks", label: "Tasks", combos: [["g", "k"]], group: "Go to" },
  { id: "goto:habits", label: "Habits", combos: [["g", "h"]], group: "Go to" },
  { id: "goto:prayers", label: "Prayers", combos: [["g", "p"]], group: "Go to" },
];

/** How long a half-typed sequence (`g`) waits for its second key. */
export const SEQUENCE_TIMEOUT_MS = 1_200;

/** The combo a keyboard event represents, with ⌘ and Ctrl folded into `mod`. */
export function comboOf(
  event: Pick<KeyboardEvent, "key" | "metaKey" | "ctrlKey" | "altKey">,
): string[] {
  const combo: string[] = [];
  if (event.metaKey || event.ctrlKey) combo.push("mod");
  if (event.altKey) combo.push("alt");
  // Shift is not part of any combo: `?` *is* Shift+/ on a US layout, so folding
  // it in would make the help key unreachable.
  combo.push(event.key.toLowerCase());
  return combo;
}

const same = (a: readonly string[], b: readonly string[]): boolean =>
  a.length === b.length && a.every((part, index) => part === b[index]);

/** The action a completed combo triggers, or `null`. */
export function matchShortcut(combo: readonly string[]): ShortcutId | null {
  for (const shortcut of SHORTCUTS) {
    if (shortcut.combos.some((candidate) => same(candidate, combo))) return shortcut.id;
  }
  return null;
}

/** Whether `combo` is the beginning of a longer sequence (`g`, then `t`). */
export function isPrefix(combo: readonly string[]): boolean {
  return SHORTCUTS.some((shortcut) =>
    shortcut.combos.some(
      (candidate) =>
        candidate.length > combo.length && same(combo, candidate.slice(0, combo.length)),
    ),
  );
}

/**
 * Whether the event landed in a field the user is typing into.
 *
 * Bare keys (`c`, `r`, `g t`) must never fire while an input has focus: `c`
 * inside the capture box is the letter c, not "open capture". Combos with ⌘/Ctrl
 * are exempt, because ⌘K from inside a search field is still the palette.
 */
export function isTypingTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName;
  // `isContentEditable` is `undefined` in jsdom, so the whole expression is
  // coerced: a predicate that returns `undefined` reads as "maybe" to callers.
  return Boolean(
    tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || target.isContentEditable,
  );
}

/** `⌘K`, `g t`, `?` — the display form the help sheet and the palette show. */
export function formatCombo(combo: readonly string[], isMac = true): string {
  return combo
    .map((part) => {
      if (part === "mod") return isMac ? "⌘" : "Ctrl";
      if (part === "alt") return isMac ? "⌥" : "Alt";
      if (part === "shift") return isMac ? "⇧" : "Shift";
      return part.toUpperCase();
    })
    .join(isMac ? "" : "+");
}
