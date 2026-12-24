import { render, screen, waitFor } from "@testing-library/react";
import { act } from "react";
import { hydrateRoot } from "react-dom/client";
import { renderToString } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ getPreferences: vi.fn() }));
vi.mock("@/lib/api", () => api);
import { render, screen } from "@testing-library/react";
import { act } from "react";
import { hydrateRoot } from "react-dom/client";
import { renderToString } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

const nav = vi.hoisted(() => ({ pathname: "/", replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => nav.pathname,
  useRouter: () => ({ replace: nav.replace }),
}));

import { AuthGate } from "./AuthGate";

describe("AuthGate", () => {
  beforeEach(() => {
    api.getPreferences.mockResolvedValue({ reduced_motion: false, high_contrast: false, large_text: false });
  });

  afterEach(() => {
    localStorage.clear();
    nav.replace.mockReset();
    api.getPreferences.mockReset();
    document.documentElement.removeAttribute("data-text");
  });

  it("applies the account preferences once a token is present", async () => {
    localStorage.setItem("relay.token", "a.b.c");
    api.getPreferences.mockResolvedValue({ reduced_motion: false, high_contrast: false, large_text: true });
    nav.pathname = "/activity";
    render(<AuthGate><p>secret</p></AuthGate>);
    await waitFor(() => expect(document.documentElement.dataset.text).toBe("large"));
    expect(api.getPreferences).toHaveBeenCalledTimes(1);
  afterEach(() => {
    localStorage.clear();
    nav.replace.mockReset();
  });

  it("sends a visitor without a token to /signin and renders nothing", () => {
    nav.pathname = "/activity";
    render(<AuthGate><p>secret</p></AuthGate>);
    expect(screen.queryByText("secret")).not.toBeInTheDocument();
    expect(nav.replace).toHaveBeenCalledWith("/signin");
  });

  it("renders children when a token is present", () => {
    localStorage.setItem("relay.token", "a.b.c");
    nav.pathname = "/activity";
    render(<AuthGate><p>secret</p></AuthGate>);
    expect(screen.getByText("secret")).toBeInTheDocument();
    expect(nav.replace).not.toHaveBeenCalled();
  });

  it("always renders the sign-in page itself", () => {
    nav.pathname = "/signin";
    render(<AuthGate><p>form</p></AuthGate>);
    expect(screen.getByText("form")).toBeInTheDocument();
    expect(nav.replace).not.toHaveBeenCalled();
  });

  it("does not redirect a signed-in visitor during hydration of a server-rendered page", async () => {
    localStorage.setItem("relay.token", "a.b.c");
    nav.pathname = "/";
    const tree = <AuthGate><p>secret</p></AuthGate>;
    const host = document.createElement("div");
    host.innerHTML = renderToString(tree);
    document.body.append(host);
    await act(async () => {
      hydrateRoot(host, tree);
    });
    expect(nav.replace).not.toHaveBeenCalled();
    expect(host.textContent).toContain("secret");
    host.remove();
  });
});
