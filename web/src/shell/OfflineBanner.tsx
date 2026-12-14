"use client";

import { useEffect, useState } from "react";
import { WifiOff } from "lucide-react";

/**
 * The offline banner (WEB-07, NFR-8).
 *
 * It reports the browser's own view of the network and nothing more: when the
 * service worker lands (WEB-08) the same banner covers "this came from cache",
 * but claiming a saved view exists before there is a cache to read from would be
 * a lie the first offline user discovers the hard way.
 *
 * `navigator.onLine` is a hint, not the truth — a captive portal says "online" —
 * so the copy says the connection is down, not that requests will fail.
 */
export function useOnline(): boolean {
  // Assume online for the first render: SSR has no `navigator`, and a banner
  // that flashes on every load trains people to ignore it.
  const [online, setOnline] = useState(true);

  useEffect(() => {
    const update = () => setOnline(navigator.onLine);
    update();
    window.addEventListener("online", update);
    window.addEventListener("offline", update);
    return () => {
      window.removeEventListener("online", update);
      window.removeEventListener("offline", update);
    };
  }, []);

  return online;
}

export function OfflineBanner() {
  const online = useOnline();
  if (online) return null;

  return (
    <div
      role="status"
      data-testid="offline-banner"
      className="flex items-center justify-center gap-2 border-b border-hairline bg-surface-2 px-4 py-1.5 text-label-sm text-muted"
    >
      <WifiOff aria-hidden className="size-3.5" />
      Offline — changes will wait until you reconnect
    </div>
  );
}
