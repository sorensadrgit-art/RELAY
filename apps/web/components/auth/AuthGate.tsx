"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, useSyncExternalStore } from "react";

import { getPreferences } from "@/lib/api";
import { getToken } from "@/lib/auth";
import { applyPreferences, cachePreferences } from "@/lib/prefs";
import { getToken } from "@/lib/auth";

const subscribe = (cb: () => void) => {
  window.addEventListener("storage", cb);
  return () => window.removeEventListener("storage", cb);
};

/** Without a token nothing but the sign-in page renders, so no request is ever made. */
export function AuthGate({ children }: { children: React.ReactNode }) {
  const pathname = usePathname() ?? "/";
  const router = useRouter();
  const open = pathname === "/signin";
  // Server snapshot is "no token": localStorage is unavailable during server render.
  const hasToken = useSyncExternalStore(subscribe, () => getToken() !== null, () => false);

  useEffect(() => {
    // Read storage here, not the rendered snapshot: during hydration the first
    // render carries the server value (no token) and would redirect a signed-in user.
    if (!open && getToken() === null) router.replace("/signin");
  }, [open, pathname, router]);

  useEffect(() => {
    // The pre-paint script only knows this browser's cache; the account is the source.
    if (!hasToken) return;
    getPreferences().then((p) => {
      applyPreferences(p);
      cachePreferences(p);
    }, () => {});
  }, [hasToken]);

  return open || hasToken ? <>{children}</> : null;
}
