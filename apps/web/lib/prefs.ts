import type { components } from "./api.d";

export type Preferences = components["schemas"]["PreferencesRead"];

export const PREFS_KEY = "relay.prefs";

const LIGHT_QUERY = "(prefers-color-scheme: light)";
const osPrefersLight = () => typeof window !== "undefined" && !!window.matchMedia?.(LIGHT_QUERY).matches;

/** Mirror the account preferences as attributes the stylesheet reads. High contrast wins;
 *  otherwise the OS colour-scheme preference picks the light token set over the dark default. */
export function applyPreferences(
  p: Preferences,
  root: HTMLElement = document.documentElement,
  prefersLight: () => boolean = osPrefersLight,
): void {
  const set = (name: string, on: boolean, value: string) =>
    on ? root.setAttribute(`data-${name}`, value) : root.removeAttribute(`data-${name}`);
  set("motion", p.reduced_motion, "reduce");
  const theme = p.high_contrast ? "contrast" : prefersLight() ? "light" : "";
  set("theme", theme !== "", theme);
  set("text", p.large_text, "large");
}

export function cachePreferences(p: Preferences): void {
  window.localStorage.setItem(PREFS_KEY, JSON.stringify(p));
}

export function readCachedPreferences(): Preferences | null {
  try {
    const raw = window.localStorage.getItem(PREFS_KEY);
    if (!raw) return null;
    const p = JSON.parse(raw) as Partial<Preferences>;
    return {
      reduced_motion: p.reduced_motion === true,
      high_contrast: p.high_contrast === true,
      large_text: p.large_text === true,
    };
  } catch {
    return null;
  }
}

// Runs before paint from layout.tsx; must stay dependency-free and tiny.
export const PREPAINT_SCRIPT = `try{var p=JSON.parse(localStorage.getItem(${JSON.stringify(PREFS_KEY)})||"{}"),h=document.documentElement;if(p.reduced_motion)h.dataset.motion="reduce";var t=p.high_contrast?"contrast":matchMedia(${JSON.stringify(LIGHT_QUERY)}).matches?"light":"";if(t)h.dataset.theme=t;if(p.large_text)h.dataset.text="large";}catch(e){}`;
