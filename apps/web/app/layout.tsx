import Link from "next/link";

import { AuthGate } from "@/components/auth/AuthGate";
import { Nav } from "@/components/nav/Nav";
import { PREPAINT_SCRIPT } from "@/lib/prefs";

import "./globals.css";

export const metadata = {
  title: "RELAY",
  description: "Public information, verified against its source.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        {/* Applies cached accessibility preferences before first paint (lib/prefs.ts). */}
        <script dangerouslySetInnerHTML={{ __html: PREPAINT_SCRIPT }} />
      </head>
      <body className="min-h-dvh">
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded focus:bg-elevated focus:px-4 focus:py-3"
        >
          Skip to content
        </a>
        <header className="mx-auto flex max-w-5xl items-center px-4 py-4 pt-[max(1rem,env(safe-area-inset-top))]">
          <Link href="/" className="text-lg font-semibold tracking-tight text-foreground">
            RELAY
          </Link>
        </header>
        <div className="mx-auto flex max-w-5xl gap-6 px-4 md:items-start">
          <Nav />
          <main id="main" className="min-w-0 flex-1 pb-24 md:pb-[max(2rem,env(safe-area-inset-bottom))]">
            <AuthGate>{children}</AuthGate>
          </main>
        </div>
      </body>
    </html>
  );
}
