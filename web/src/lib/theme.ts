"use client";

import { useCallback, useEffect, useSyncExternalStore } from "react";

/**
 * Theme handling: dark is the product's primary experience (sheet), light is the
 * inverted set, and "system" follows the OS preference. The choice is stored in
 * localStorage and applied to `<html data-theme>` *before paint* by the inline
 * script below, so a dark-first user never sees a white flash.
 *
 * Everything except `useThemeMode` is pure so it can be tested without React.
 */

export type ThemeMode = "system" | "dark" | "light";
export type ResolvedTheme = "dark" | "light";

export const THEME_STORAGE_KEY = "tartib.theme";
export const DEFAULT_THEME_MODE: ThemeMode = "system";

export function isThemeMode(value: unknown): value is ThemeMode {
  return value === "system" || value === "dark" || value === "light";
}

export function resolveTheme(mode: ThemeMode, prefersLight: boolean): ResolvedTheme {
  if (mode === "system") return prefersLight ? "light" : "dark";
  return mode;
}

export function readThemeMode(storage: Pick<Storage, "getItem"> | null | undefined): ThemeMode {
  try {
    const raw = storage?.getItem(THEME_STORAGE_KEY);
    return isThemeMode(raw) ? raw : DEFAULT_THEME_MODE;
  } catch {
    // Private mode / blocked storage: fall back rather than crash the app.
    return DEFAULT_THEME_MODE;
  }
}

export function writeThemeMode(
  storage: Pick<Storage, "setItem"> | null | undefined,
  mode: ThemeMode,
): void {
  try {
    storage?.setItem(THEME_STORAGE_KEY, mode);
  } catch {
    // Ignore: the theme still applies for this session.
  }
}

export function applyTheme(theme: ResolvedTheme, root: HTMLElement): void {
  root.dataset.theme = theme;
  root.style.colorScheme = theme;
}

const PREFERS_LIGHT_QUERY = "(prefers-color-scheme: light)";

export function prefersLight(media: Pick<MediaQueryList, "matches"> | null | undefined): boolean {
  return media?.matches ?? false;
}

/**
 * Runs in `<head>` before the first paint. Deliberately tiny, dependency-free
 * and defensive: it must never throw, because a throw here leaves the page
 * unstyled rather than merely light.
 */
export const themeInitScript = `(function(){try{var k="${THEME_STORAGE_KEY}";var m=localStorage.getItem(k);if(m!=="dark"&&m!=="light"){m="system"}var t=m==="system"?(window.matchMedia&&window.matchMedia("${PREFERS_LIGHT_QUERY}").matches?"light":"dark"):m;var e=document.documentElement;e.dataset.theme=t;e.style.colorScheme=t}catch(_){}})();`;

/* ---- the stored mode, as an external store ------------------------------- */

const modeListeners = new Set<() => void>();
let cachedMode: ThemeMode | null = null;

function getModeSnapshot(): ThemeMode {
  cachedMode ??= readThemeMode(window.localStorage);
  return cachedMode;
}

function getModeServerSnapshot(): ThemeMode {
  return DEFAULT_THEME_MODE;
}

function subscribeMode(listener: () => void): () => void {
  modeListeners.add(listener);
  window.addEventListener("storage", listener);
  return () => {
    modeListeners.delete(listener);
    window.removeEventListener("storage", listener);
  };
}

function setStoredMode(mode: ThemeMode): void {
  cachedMode = mode;
  writeThemeMode(window.localStorage, mode);
  for (const listener of modeListeners) listener();
}

/** Test-only: drops the module-level cache so a test can start from empty storage. */
export function resetThemeModeCache(): void {
  cachedMode = null;
}

/* ---- the OS preference, as an external store ----------------------------- */

function mediaQuery(): MediaQueryList | null {
  return typeof window !== "undefined" && typeof window.matchMedia === "function"
    ? window.matchMedia(PREFERS_LIGHT_QUERY)
    : null;
}

function getSystemSnapshot(): boolean {
  return prefersLight(mediaQuery());
}

function getSystemServerSnapshot(): boolean {
  return false;
}

function subscribeSystem(listener: () => void): () => void {
  const media = mediaQuery();
  if (!media) return () => {};
  media.addEventListener("change", listener);
  return () => media.removeEventListener("change", listener);
}

export function useThemeMode(): {
  mode: ThemeMode;
  theme: ResolvedTheme;
  setMode: (mode: ThemeMode) => void;
} {
  const mode = useSyncExternalStore(subscribeMode, getModeSnapshot, getModeServerSnapshot);
  const systemLight = useSyncExternalStore(
    subscribeSystem,
    getSystemSnapshot,
    getSystemServerSnapshot,
  );
  const theme = resolveTheme(mode, systemLight);

  // Touches only the DOM: no state is set here, so there is no cascade.
  useEffect(() => {
    applyTheme(theme, document.documentElement);
  }, [theme]);

  const setMode = useCallback((next: ThemeMode) => setStoredMode(next), []);

  return { mode, theme, setMode };
}
