import type { Metadata, Viewport } from "next";
import { JetBrains_Mono, Plus_Jakarta_Sans } from "next/font/google";
import type { ReactNode } from "react";
import { Toaster } from "@/design/components";
import { themeInitScript } from "@/lib/theme";
import "./globals.css";

/**
 * Typography comes from the Figma sheet (D-96): Plus Jakarta Sans for prose and
 * labels, JetBrains Mono for every time, duration and count. Both are exposed as
 * CSS variables so `tokens.css` owns the font stack.
 */
const sans = Plus_Jakarta_Sans({
  subsets: ["latin"],
  display: "swap",
  variable: "--font-plus-jakarta",
});

const mono = JetBrains_Mono({
  subsets: ["latin"],
  display: "swap",
  variable: "--font-jetbrains-mono",
});

export const metadata: Metadata = {
  title: { default: "Tartib", template: "%s · Tartib" },
  description: "Your calendar, planned around prayer.",
  applicationName: "Tartib",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  themeColor: "#0d1017",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className={`${sans.variable} ${mono.variable} h-full`} suppressHydrationWarning>
      <head>
        {/*
          Applies the stored theme before the first paint so a dark-first user
          never sees a light flash. Inline by necessity: a module arrives after
          paint.
        */}
        <script dangerouslySetInnerHTML={{ __html: themeInitScript }} />
      </head>
      <body className="flex min-h-full flex-col">
        {children}
        {/* One toaster for the whole app: the login screen reports errors too. */}
        <Toaster />
      </body>
    </html>
  );
}
