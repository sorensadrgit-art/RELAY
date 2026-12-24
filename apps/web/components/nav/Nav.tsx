"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const ITEMS = [
  { href: "/", label: "Home", match: (p: string) => p === "/" || p.startsWith("/task/") },
  { href: "/activity", label: "Activity", match: (p: string) => p.startsWith("/activity") },
  { href: "/saved", label: "Saved", match: (p: string) => p.startsWith("/saved") },
  { href: "/settings", label: "Settings", match: (p: string) => p.startsWith("/settings") },
];

/** Bottom bar on phones, left rail from md (spec §5). Exactly four items. */
export function Nav() {
  const pathname = usePathname() ?? "/";
  if (pathname === "/signin") return null; // every destination would bounce straight back here
  return (
    <nav
      aria-label="Main"
      className="fixed inset-x-0 bottom-0 z-40 border-t border-muted/20 bg-surface pb-[env(safe-area-inset-bottom)] md:static md:w-44 md:shrink-0 md:border-t-0 md:bg-transparent md:pb-0"
    >
      <ul className="flex justify-around md:flex-col md:gap-1">
        {ITEMS.map((item) => {
          const current = item.match(pathname);
          return (
            <li key={item.href} className="md:w-full">
              <Link
                href={item.href}
                aria-current={current ? "page" : undefined}
                className={`flex min-h-11 items-center justify-center px-3 font-medium md:justify-start md:rounded-lg ${
                  current ? "text-accent md:bg-surface" : "text-muted"
                }`}
              >
                {item.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
