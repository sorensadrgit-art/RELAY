import type { components } from "./api.d";

export type Preferences = components["schemas"]["PreferencesRead"];

export const PREFS_KEY = "relay.prefs";

/** Mirror the account preferences as attributes the stylesheet reads. */
export function applyPreferences(p: Preferences, root: HTMLElement = document.documentElement): void {
  const set = (name: string, on: boolean, value: string) =>
    on ? root.setAttribute(`data-${name}`, value) : root.removeAttribute(`data-${name}`);
  set("motion", p.reduced_motion, "reduce");
  set("theme", p.high_contrast, "contrast");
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
export const PREPAINT_SCRIPT = `try{var p=JSON.parse(localStorage.getItem(${JSON.stringify(PREFS_KEY)})||"{}"),h=document.documentElement;if(p.reduced_motion)h.dataset.motion="reduce";if(p.high_contrast)h.dataset.theme="contrast";if(p.large_text)h.dataset.text="large";}catch(e){}`;
