import Link from "next/link";

/**
 * The 404 (WEB-07).
 *
 * A stale bookmark or a hand-typed URL is the usual way here, so the page names
 * the one destination that always exists instead of apologising.
 */
export default function NotFound() {
  return (
    <main className="grid min-h-dvh place-items-center bg-canvas px-6" data-testid="not-found">
      <div className="max-w-sm text-center">
        <p className="font-mono text-mono-lg text-faint">404</p>
        <h1 className="mt-2 text-headline-md font-semibold tracking-tight">
          Nothing at this address
        </h1>
        <p className="mt-2 text-body-sm text-muted">
          The link may be from an older version, or the page moved.
        </p>
        <Link
          href="/today"
          className="mt-6 inline-flex h-10 items-center rounded-control bg-primary px-4 text-body-sm font-medium text-on-primary"
        >
          Go to Today
        </Link>
      </div>
    </main>
  );
}
