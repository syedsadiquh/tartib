"use client";

/**
 * Placeholder for the Today screen. WEB-10 replaces the body of this file with
 * `features/today`; it exists so `/` has somewhere real to redirect to and so
 * the shell has a first route to render.
 */
export default function TodayPage() {
  return (
    <main className="mx-auto w-full max-w-2xl px-6 py-10">
      {/* h2, not h1: the shell header already renders the screen title as the
          page's single h1 (see shell/Header.tsx); every other placeholder
          page follows the same hierarchy via PlaceholderPage. */}
      <h2 className="text-2xl font-semibold tracking-tight">Today</h2>
      <p className="mt-2 text-sm text-neutral-500">
        Skeleton only — the Today screen lands in WEB-10.
      </p>
    </main>
  );
}
