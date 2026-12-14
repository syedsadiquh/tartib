"use client";

import { useEffect } from "react";

/**
 * The root error boundary (WEB-07).
 *
 * `global-error.tsx` replaces the root layout when *that* throws, so it has to
 * bring its own `<html>`/`<body>` and cannot use a component that depends on the
 * layout's providers. Hence plain markup and an inline style rather than the
 * design tokens — the stylesheet may be exactly what failed.
 */
export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <html lang="en">
      <body
        style={{
          margin: 0,
          minHeight: "100vh",
          display: "grid",
          placeItems: "center",
          background: "#0d1017",
          color: "#e7e9ee",
          fontFamily: "system-ui, sans-serif",
        }}
      >
        <main
          style={{ maxWidth: 420, padding: 24, textAlign: "center" }}
          data-testid="global-error"
        >
          <h1 style={{ fontSize: 20, fontWeight: 600 }}>Tartib could not start</h1>
          <p style={{ marginTop: 8, color: "#9aa1ad", fontSize: 14 }}>
            Nothing was written to your calendar. Reload to try again.
          </p>
          <button
            type="button"
            onClick={reset}
            style={{
              marginTop: 20,
              padding: "10px 16px",
              borderRadius: 10,
              border: "1px solid #2a2f3a",
              background: "#161a22",
              color: "inherit",
              fontSize: 14,
              cursor: "pointer",
            }}
          >
            Reload
          </button>
          {error.digest && (
            <p style={{ marginTop: 16, color: "#6b7280", fontSize: 12, fontFamily: "monospace" }}>
              reference {error.digest}
            </p>
          )}
        </main>
      </body>
    </html>
  );
}
