// Dev auth for Plan 1: the bearer token lives in localStorage, never in the bundle.
// Set it once in the browser console: localStorage.setItem("relay.token", "<jwt>")
export const TOKEN_KEY = "relay.token";

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}
