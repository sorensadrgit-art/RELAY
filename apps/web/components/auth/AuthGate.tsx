"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, useSyncExternalStore } from "react";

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
    if (!open && !hasToken) router.replace("/signin");
  }, [open, hasToken, router]);

  return open || hasToken ? <>{children}</> : null;
}
