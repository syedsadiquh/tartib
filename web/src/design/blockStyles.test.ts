import { describe, expect, it } from "vitest";
import { BLOCK_KINDS, BLOCK_STYLES, PINNED, blockStyle, proposalStyle } from "./blockStyles";

/**
 * The block mapping is the one place a colour decision is made, so a missing
 * icon or label is a real defect: the sheet requires colour never to be the only
 * signal, and a tint with no label fails that.
 */
describe("block styles", () => {
  it("covers the five kinds the plan names", () => {
    expect(BLOCK_KINDS).toEqual(["meeting", "prayer", "qada", "habit", "task_chunk"]);
  });

  it("gives every kind an icon, a label and a colour variable", () => {
    for (const kind of BLOCK_KINDS) {
      const style = blockStyle(kind);
      expect(style.label.length, `${kind} has no label`).toBeGreaterThan(0);
      expect(style.icon, `${kind} has no icon`).toBeTruthy();
      expect(style.colorVar.startsWith("--"), `${kind} colour must be a CSS variable`).toBe(true);
      expect(style.bgVar.startsWith("--"), `${kind} background must be a CSS variable`).toBe(true);
    }
  });

  it("keeps meetings read-only and prayers pill-shaped", () => {
    expect(BLOCK_STYLES.meeting.readOnly).toBe(true);
    expect(BLOCK_STYLES.prayer.pill).toBe(true);
    expect(BLOCK_STYLES.qada.filled).toBe(true);
    expect(BLOCK_STYLES.meeting.readOnly).not.toBe(BLOCK_STYLES.habit.readOnly);
  });

  it("draws a proposal as a hollow ghost in its kind's colour", () => {
    const ghost = proposalStyle("task_chunk");
    expect(ghost.background).toBe("transparent");
    expect(ghost.borderVar).toBe(BLOCK_STYLES.task_chunk.colorVar);
    expect(ghost.tag).toBe("NEW");
  });

  it("keeps the pin badge on its own token", () => {
    expect(PINNED.colorVar).toBe("--pinned");
    expect(PINNED.icon).toBeTruthy();
  });
});
