import { QueryClient } from "@tanstack/react-query";

/**
 * Query client defaults (WEB-04). One place, so a screen cannot quietly opt out
 * of the retry policy.
 *
 * - `staleTime: 30s` — the schedule only changes when we change it, and every
 *   mutation invalidates what it touched; refetching on every mount would make
 *   the timeline flicker for no new information.
 * - `refetchOnWindowFocus: true` — the phone comes back to the tab hours later
 *   and should not show yesterday's plan as if it were live.
 * - queries retry once (a blip), mutations never (a double-submitted write is
 *   worse than an error message; the Idempotency-Key covers the network case).
 */
export const QUERY_DEFAULTS = {
  staleTime: 30_000,
  refetchOnWindowFocus: true,
  retry: 1,
} as const;

export function makeQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: QUERY_DEFAULTS.staleTime,
        refetchOnWindowFocus: QUERY_DEFAULTS.refetchOnWindowFocus,
        retry: QUERY_DEFAULTS.retry,
      },
      mutations: {
        retry: 0,
      },
    },
  });
}

/** Browser singleton; `(app)/layout.tsx` provides it through `QueryClientProvider`. */
let browserClient: QueryClient | undefined;

export function getQueryClient(): QueryClient {
  if (!browserClient) browserClient = makeQueryClient();
  return browserClient;
}
