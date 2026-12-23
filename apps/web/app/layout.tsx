import Link from "next/link";

import "./globals.css";

export const metadata = {
  title: "RELAY",
  description: "Public information, verified against its source.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-dvh">
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded focus:bg-elevated focus:px-4 focus:py-3"
        >
          Skip to content
        </a>
        <header className="mx-auto flex max-w-3xl items-center px-4 py-4 pt-[max(1rem,env(safe-area-inset-top))]">
          <Link href="/" className="text-lg font-semibold tracking-tight text-foreground">
            RELAY
          </Link>
        </header>
        <main id="main" className="mx-auto max-w-3xl px-4 pb-[max(2rem,env(safe-area-inset-bottom))]">
          {children}
        </main>
      </body>
    </html>
  );
}
