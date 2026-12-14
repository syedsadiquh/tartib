import { Suspense } from "react";
import { LoginForm } from "@/features/auth/LoginForm";

/**
 * `/login` (WEB-05).
 *
 * `LoginForm` reads `?next=` with `useSearchParams`, which in the App Router
 * requires a Suspense boundary in the static shell — without it the whole route
 * opts out of prerendering and the build says so.
 */
export default function LoginPage() {
  return (
    <Suspense fallback={null}>
      <LoginForm />
    </Suspense>
  );
}
