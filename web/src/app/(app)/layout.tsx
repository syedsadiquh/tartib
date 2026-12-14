"use client";

import { QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { getQueryClient } from "@/api/queryClient";
import { AppShell } from "@/shell/AppShell";
import { AuthGate } from "@/shell/AuthGate";
import { LiveVersionWatcher } from "@/shell/LiveVersionWatcher";
import { AddPasskeyCard } from "@/features/auth/AddPasskeyCard";

/**
 * The authenticated shell (WEB-03 §3.1): providers, the auth guard, the shell and
 * one toaster.
 *
 * It is a client layout because the guard is a client fetch — the API owns the
 * session cookie, so there is nothing for a server component to read that would
 * be more truthful than `GET /auth/me`.
 */
export default function AppLayout({ children }: { children: ReactNode }) {
  const queryClient = getQueryClient();

  return (
    <QueryClientProvider client={queryClient}>
      <AuthGate>
        <LiveVersionWatcher />
        <AppShell>
          <AddPasskeyCard />
          {children}
        </AppShell>
      </AuthGate>
    </QueryClientProvider>
  );
}
