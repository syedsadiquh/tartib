"use client";

import { usePathname } from "next/navigation";
import { useEffect } from "react";
import type { ReactNode } from "react";
import { useMe } from "@/api/hooks/useMe";
import { Skeleton } from "@/design/components";
import { useNavigate } from "@/shell/useNavigate";

/**
 * The auth guard (WEB-03 §3.1).
 *
 * `GET /api/v1/auth/me` is the check: the API client already redirects on a 401,
 * and this repeats it from the shell so a session that expires while the app is
 * open lands on `/login?next=` rather than on a screen full of failed queries.
 *
 * The skeleton is deliberate — redirecting before the first answer would flash
 * `/login` at a signed-in user on every cold load.
 */
export function AuthGate({ children }: { children: ReactNode }) {
  const { data, isError, isLoading } = useMe();
  const pathname = usePathname();
  const navigate = useNavigate();

  useEffect(() => {
    if (!isError) return;
    navigate(`/login?next=${encodeURIComponent(pathname)}`);
  }, [isError, navigate, pathname]);

  if (isLoading || isError || !data) {
    return (
      <div data-testid="auth-loading" className="p-6">
        <Skeleton lines={3} />
      </div>
    );
  }

  return <>{children}</>;
}
