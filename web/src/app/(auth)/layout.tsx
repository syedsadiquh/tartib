import type { ReactNode } from "react";

/**
 * The unauthenticated shell (WEB-05): one centred column, no nav.
 *
 * It has its own layout so `/login` never renders inside the rail — a signed-out
 * visitor should not see a navigation that only leads back to a redirect.
 */
export default function AuthLayout({ children }: { children: ReactNode }) {
  return <main className="grid min-h-dvh place-items-center bg-canvas px-6 py-12">{children}</main>;
}
