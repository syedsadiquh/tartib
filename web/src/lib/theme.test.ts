import { renderHook, act } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  DEFAULT_THEME_MODE,
  THEME_STORAGE_KEY,
  applyTheme,
  isThemeMode,
  prefersLight,
  readThemeMode,
  resetThemeModeCache,
  resolveTheme,
  themeInitScript,
  useThemeMode,
  writeThemeMode,
} from "./theme";

/**
 * Dark is the primary experience and the stored choice is applied before paint,
 * so these tests cover the two ways that can go wrong: a bad stored value
 * breaking the app, and the pre-paint script disagreeing with the React path.
 */

function stubMatchMedia(matches: boolean) {
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches,
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })) as unknown as typeof window.matchMedia;
}

beforeEach(() => {
  window.localStorage.clear();
  resetThemeModeCache();
  document.documentElement.removeAttribute("data-theme");
  document.documentElement.style.colorScheme = "";
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("resolveTheme", () => {
  it("follows the OS when the mode is system", () => {
    expect(resolveTheme("system", true)).toBe("light");
    expect(resolveTheme("system", false)).toBe("dark");
  });

  it("lets an explicit choice win over the OS", () => {
    expect(resolveTheme("dark", true)).toBe("dark");
    expect(resolveTheme("light", false)).toBe("light");
  });
});

describe("readThemeMode", () => {
  it("defaults to system when nothing is stored", () => {
    expect(readThemeMode(window.localStorage)).toBe(DEFAULT_THEME_MODE);
  });

  it("ignores a stored value that is not a mode", () => {
    window.localStorage.setItem(THEME_STORAGE_KEY, "sepia");
    expect(readThemeMode(window.localStorage)).toBe("system");
  });

  it("survives storage that throws", () => {
    const hostile = {
      getItem: () => {
        throw new Error("blocked");
      },
    };
    expect(readThemeMode(hostile)).toBe("system");
    expect(readThemeMode(null)).toBe("system");
  });

  it("recognises the three modes only", () => {
    expect(["system", "dark", "light"].every(isThemeMode)).toBe(true);
    expect(isThemeMode("sepia")).toBe(false);
    expect(isThemeMode(null)).toBe(false);
  });
});

describe("writeThemeMode", () => {
  it("persists the choice", () => {
    writeThemeMode(window.localStorage, "light");
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe("light");
  });

  it("swallows a storage failure", () => {
    const hostile = {
      setItem: () => {
        throw new Error("quota");
      },
    };
    expect(() => writeThemeMode(hostile, "dark")).not.toThrow();
  });
});

describe("applyTheme", () => {
  it("stamps the theme and the colour scheme on the root", () => {
    applyTheme("light", document.documentElement);
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(document.documentElement.style.colorScheme).toBe("light");
  });
});

describe("themeInitScript", () => {
  it("applies a stored light choice before paint", () => {
    window.localStorage.setItem(THEME_STORAGE_KEY, "light");
    new Function(themeInitScript)();
    expect(document.documentElement.dataset.theme).toBe("light");
  });

  it("follows the OS when the mode is system", () => {
    stubMatchMedia(true);
    new Function(themeInitScript)();
    expect(document.documentElement.dataset.theme).toBe("light");
  });

  it("falls back to dark on a corrupt value and never throws", () => {
    stubMatchMedia(false);
    window.localStorage.setItem(THEME_STORAGE_KEY, "{}");
    expect(() => new Function(themeInitScript)()).not.toThrow();
    expect(document.documentElement.dataset.theme).toBe("dark");
  });
});

describe("prefersLight", () => {
  it("treats a missing media query as dark", () => {
    expect(prefersLight(null)).toBe(false);
    expect(prefersLight({ matches: true })).toBe(true);
  });
});

describe("useThemeMode", () => {
  it("adopts the stored mode after mount", async () => {
    stubMatchMedia(false);
    window.localStorage.setItem(THEME_STORAGE_KEY, "light");
    const { result } = renderHook(() => useThemeMode());

    await act(async () => {});
    expect(result.current.mode).toBe("light");
    expect(result.current.theme).toBe("light");
    expect(document.documentElement.dataset.theme).toBe("light");
  });

  it("persists and applies a new choice", async () => {
    stubMatchMedia(false);
    const { result } = renderHook(() => useThemeMode());
    await act(async () => {});

    act(() => result.current.setMode("light"));

    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe("light");
    expect(document.documentElement.dataset.theme).toBe("light");
  });
});
