"use client";

import { useRouter } from "next/navigation";
import { useCallback } from "react";

/**
 * `router.push` with a plain string.
 *
 * `typedRoutes` narrows the argument to routes that exist at build time, which
 * is a good check for a literal and useless for a URL assembled from the current
 * pathname plus a query flag (`?capture=1`). Every caller in the shell builds
 * one of those, so the narrowing happens here once, with the reason attached,
 * instead of as a cast scattered across the shell.
 */
export type Href = Parameters<ReturnType<typeof useRouter>["push"]>[0];

export function useNavigate() {
  const router = useRouter();
  return useCallback((href: string) => router.push(href as Href), [router]);
}

/** `?flag=1` on the current route — the shell's overlay convention (plan 07 §3.1). */
export function withFlag(pathname: string, flag: "capture" | "palette" | "review"): string {
  return `${pathname}?${flag}=1`;
}
