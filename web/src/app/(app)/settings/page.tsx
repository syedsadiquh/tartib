"use client";

import { PlaceholderPage } from "@/shell/PlaceholderPage";
import { VersionFooter } from "@/shell/VersionSurfaces";

/** Placeholder for settings — replaced by WEB-24. */
export default function Page() {
  return (
    <div>
      <PlaceholderPage title="Settings" owner="WEB-24" />
      {/* The version footer belongs to Settings → Account (F-07); the placeholder
          carries it so the surface exists before WEB-24 does. */}
      <div className="mx-auto w-full max-w-2xl px-6 pb-10">
        <VersionFooter />
      </div>
    </div>
  );
}
