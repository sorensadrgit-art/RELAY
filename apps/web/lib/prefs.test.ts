import { afterEach, describe, expect, it, vi } from "vitest";

import { clearToken, ownerIdFromToken, setToken } from "./auth";
import { applyPreferences, cachePreferences, PREPAINT_SCRIPT, readCachedPreferences } from "./prefs";

const ON = { reduced_motion: true, high_contrast: true, large_text: true };
const OFF = { reduced_motion: false, high_contrast: false, large_text: false };

describe("preferences", () => {
  afterEach(() => localStorage.clear());

  it("maps preferences to data attributes on <html> and removes them when off", () => {
    const root = document.createElement("html");
    applyPreferences(ON, root);
    expect(root.dataset.motion).toBe("reduce");
    expect(root.dataset.theme).toBe("contrast");
    expect(root.dataset.text).toBe("large");
    applyPreferences(OFF, root);
    expect(root.dataset.motion).toBeUndefined();
    expect(root.dataset.theme).toBeUndefined();
    expect(root.dataset.text).toBeUndefined();
  });

  it("falls back to the light token set when the OS prefers light and high contrast is off", () => {
    const root = document.createElement("html");
    applyPreferences(OFF, root, () => true);
    expect(root.dataset.theme).toBe("light");
    applyPreferences(ON, root, () => true);
    expect(root.dataset.theme).toBe("contrast");
    applyPreferences(OFF, root, () => false);
    expect(root.dataset.theme).toBeUndefined();
  });

  it("the pre-paint script makes the same theme choice before React loads", () => {
    cachePreferences(OFF);
    const light = vi.spyOn(window, "matchMedia").mockImplementation(() => ({ matches: true }) as MediaQueryList);
    try {
      new Function(PREPAINT_SCRIPT)();
      expect(document.documentElement.dataset.theme).toBe("light");
    } finally {
      light.mockRestore();
      delete document.documentElement.dataset.theme;
    }
  });

  it("caches preferences for the pre-paint script and tolerates garbage", () => {
    expect(readCachedPreferences()).toBeNull();
    cachePreferences(ON);
    expect(readCachedPreferences()).toEqual(ON);
    localStorage.setItem("relay.prefs", "{not json");
    expect(readCachedPreferences()).toBeNull();
  });
});

describe("auth helpers", () => {
  afterEach(() => localStorage.clear());

  it("reads the owner id from the token payload without verifying it", () => {
    const payload = btoa(JSON.stringify({ sub: "8d3a2f3e-0000-4000-8000-000000000042" }))
      .replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
    expect(ownerIdFromToken(`eyJhbGciOiJFUzI1NiJ9.${payload}.sig`)).toBe("8d3a2f3e-0000-4000-8000-000000000042");
    expect(ownerIdFromToken("garbage")).toBeNull();
    expect(ownerIdFromToken("a.!!.c")).toBeNull();
  });

  it("stores and clears the token", () => {
    setToken("a.b.c");
    expect(localStorage.getItem("relay.token")).toBe("a.b.c");
    clearToken();
    expect(localStorage.getItem("relay.token")).toBeNull();
  });
});
