import { afterEach, describe, expect, it } from "vitest";

import { clearToken, ownerIdFromToken, setToken } from "./auth";
import { applyPreferences, cachePreferences, readCachedPreferences } from "./prefs";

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
