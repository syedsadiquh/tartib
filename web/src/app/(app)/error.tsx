"use client";

import { useEffect } from "react";
import { ErrorState } from "@/design/components";

/**
 * The authenticated area's error boundary (WEB-07).
 *
 * A render error inside a screen must not blank the shell: the rail, the tab bar
 * and the way back stay, and the failing panel offers a retry that re-renders
 * the segment (`reset`) instead of reloading the app and losing every cache.
 */
export default function AppError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    // The API's errors are surfaced by the query layer; a render error is a bug
    // and belongs in the console with its digest, which is what the server log
    // keys on.
    console.error(error);
  }, [error]);

  return (
    <div className="mx-auto w-full max-w-2xl px-6 py-10" data-testid="app-error">
      <ErrorState
        title="This screen broke"
        message="The rest of the app still works. Try again, or go back to Today."
        onRetry={reset}
      />
      {error.digest && (
        <p className="mt-4 text-center font-mono text-mono-sm text-faint">
          reference {error.digest}
        </p>
      )}
    </div>
  );
}
