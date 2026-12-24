// Dev auth: the bearer token lives in localStorage, never in the bundle. The
// sign-in page stores it; a hosted identity provider is not wired yet (Plan 3 ruling).
import { applyPreferences, PREFS_KEY } from "./prefs";

export const TOKEN_KEY = "relay.token";
export const EXPIRED_MESSAGE = "Sign-in token missing or expired.";

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string): void {
  window.localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken(): void {
  window.localStorage.removeItem(TOKEN_KEY);
  window.localStorage.removeItem(PREFS_KEY);
  applyPreferences({ reduced_motion: false, high_contrast: false, large_text: false });
}

/** The `sub` claim, read without verification: display only, never authorization. */
export function ownerIdFromToken(token: string): string | null {
  const part = token.split(".")[1];
  if (!part) return null;
  try {
    const json = atob(part.replace(/-/g, "+").replace(/_/g, "/"));
    const sub = (JSON.parse(json) as { sub?: unknown }).sub;
    return typeof sub === "string" ? sub : null;
  } catch {
    return null;
  }
}
