import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { axe } from "jest-axe";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({
  getPreferences: vi.fn(),
  patchPreferences: vi.fn(),
  getUsage: vi.fn(),
  exportData: vi.fn(),
  requestDeletion: vi.fn(),
}));
vi.mock("@/lib/api", () => api);
const nav = vi.hoisted(() => ({ replace: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => nav }));

import SettingsPage from "./page";

const OWNER = "8d3a2f3e-0000-4000-8000-000000000042";
const TOKEN = `eyJhbGciOiJFUzI1NiJ9.${btoa(JSON.stringify({ sub: OWNER })).replace(/=+$/, "")}.sig`;
const PREFS = { reduced_motion: false, high_contrast: false, large_text: false };
const USAGE = {
  period_start: "2026-12-01T00:00:00Z",
  tasks_created: 3,
  tasks_verified: 2,
  tool_actions: 12,
  est_cost_cents: 45,
  tasks_today: 0,
  limits: { active_tasks: 3, tool_actions: 200, cost_cap_cents: 500, daily_tasks: null as number | null },
};

describe("SettingsPage", () => {
  beforeEach(() => {
    localStorage.clear();
    localStorage.setItem("relay.token", TOKEN);
    document.documentElement.removeAttribute("data-motion");
    nav.replace.mockReset();
    api.getPreferences.mockReset().mockResolvedValue(PREFS);
    api.patchPreferences.mockReset().mockImplementation(async (p: Partial<typeof PREFS>) => ({ ...PREFS, ...p }));
    api.getUsage.mockReset().mockResolvedValue(USAGE);
    api.exportData.mockReset().mockResolvedValue({ exported_at: "2026-12-23T10:00:00Z", tasks: [] });
    api.requestDeletion.mockReset().mockResolvedValue({ status: "completed", deleted: { tasks: 3 } });
  });

  it("applies and caches the server preferences on load, and drops them on sign out", async () => {
    api.getPreferences.mockResolvedValue({ ...PREFS, high_contrast: true });
    render(<SettingsPage />);
    await waitFor(() => expect(document.documentElement.dataset.theme).toBe("contrast"));
    expect(JSON.parse(localStorage.getItem("relay.prefs")!)).toMatchObject({ high_contrast: true });
    await userEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(localStorage.getItem("relay.prefs")).toBeNull();
    expect(document.documentElement.dataset.theme).toBeUndefined();
  });

  it("keeps a newer toggle when an older patch response arrives last", async () => {
    const pending: Array<(p: typeof PREFS) => void> = [];
    api.patchPreferences.mockImplementation(() => new Promise<typeof PREFS>((r) => pending.push(r)));
    render(<SettingsPage />);
    await userEvent.click(await screen.findByRole("switch", { name: "High contrast" }));
    await userEvent.click(screen.getByRole("switch", { name: "Large text" }));
    await act(async () => pending[1]!({ ...PREFS, high_contrast: true, large_text: true }));
    await act(async () => pending[0]!({ ...PREFS, high_contrast: true }));
    expect(screen.getByRole("switch", { name: "Large text" })).toBeChecked();
    expect(document.documentElement.dataset.text).toBe("large");
    expect(JSON.parse(localStorage.getItem("relay.prefs")!)).toMatchObject({ high_contrast: true, large_text: true });
  });

  it("shows the profile, usage and preferences, and is axe clean", async () => {
    const { container } = render(<SettingsPage />);
    expect(await screen.findByText(OWNER)).toBeInTheDocument();
    // The count is for the month, the limit for one task: never one "of" the other.
    expect(await screen.findByText("12")).toBeInTheDocument();
    expect(screen.queryByText("12 of 200")).not.toBeInTheDocument();
    expect(screen.getByText("200 actions, $5.00")).toBeInTheDocument();
    expect(screen.getByText("$0.45")).toBeInTheDocument();
    // period_start is a UTC day boundary; it must not slip to the previous day in western zones
    expect(screen.getByText("12/1/2026")).toBeInTheDocument();
    expect(screen.getByRole("switch", { name: "Reduced motion" })).not.toBeChecked();
    expect(await axe(container)).toHaveNoViolations();
  });

  it("shows today's count only when there is a daily limit", async () => {
    const { unmount } = render(<SettingsPage />);
    expect(await screen.findByText("Tasks created")).toBeInTheDocument();
    expect(screen.queryByText("Tasks today")).not.toBeInTheDocument();
    unmount();
    api.getUsage.mockResolvedValue({ ...USAGE, tasks_today: 1, limits: { ...USAGE.limits, daily_tasks: 4 } });
    render(<SettingsPage />);
    expect(await screen.findByText("1 of 4")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Delete everything" }));
    expect(screen.getByText(/and today's task count until the day ends/)).toBeInTheDocument();
  });

  it("toggles a preference, saves it and applies it to the document", async () => {
    render(<SettingsPage />);
    const toggle = await screen.findByRole("switch", { name: "Reduced motion" });
    await userEvent.click(toggle);
    expect(api.patchPreferences).toHaveBeenCalledWith({ reduced_motion: true });
    await waitFor(() => expect(document.documentElement.dataset.motion).toBe("reduce"));
    expect(JSON.parse(localStorage.getItem("relay.prefs")!).reduced_motion).toBe(true);
  });

  it("rolls a preference back when saving fails", async () => {
    api.patchPreferences.mockRejectedValueOnce(new Error("Request failed (500)"));
    render(<SettingsPage />);
    await userEvent.click(await screen.findByRole("switch", { name: "Large text" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Request failed (500)");
    expect(screen.getByRole("switch", { name: "Large text" })).not.toBeChecked();
    expect(document.documentElement.dataset.text).toBeUndefined();
  });

  it("links to the privacy notice", async () => {
    render(<SettingsPage />);
    expect(await screen.findByRole("link", { name: "Privacy notice" })).toHaveAttribute(
      "href",
      "https://github.com/sorensadrgit-art/RELAY/blob/main/docs/PRIVACY.md",
    );
  });

  it("downloads an export through an attached anchor and revokes the blob URL afterwards", async () => {
    const createObjectURL = vi.fn(() => "blob:x");
    const revokeObjectURL = vi.fn();
    Object.assign(URL, { createObjectURL, revokeObjectURL });
    let atClick: { connected: boolean; revoked: number } | null = null;
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      atClick = { connected: this.isConnected, revoked: revokeObjectURL.mock.calls.length };
    });
    render(<SettingsPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Export my data" }));
    await waitFor(() => expect(click).toHaveBeenCalled());
    expect(api.exportData).toHaveBeenCalled();
    expect(createObjectURL).toHaveBeenCalled();
    // Firefox ignores a click on a detached anchor, and a URL revoked before the click lands downloads nothing.
    expect(atClick).toEqual({ connected: true, revoked: 0 });
    await waitFor(() => expect(revokeObjectURL).toHaveBeenCalledWith("blob:x"));
    expect(document.querySelector("a[download]")).toBeNull();
  });

  it("deletes everything only after a confirm step, then signs out", async () => {
    render(<SettingsPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Delete everything" }));
    expect(api.requestDeletion).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(nav.replace).toHaveBeenCalledWith("/signin"));
    expect(localStorage.getItem("relay.token")).toBeNull();
  });

  it("keeps the token and shows the server message when deletion is refused", async () => {
    api.requestDeletion.mockRejectedValueOnce(new Error("A task is still running"));
    render(<SettingsPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Delete everything" }));
    await userEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("A task is still running");
    expect(localStorage.getItem("relay.token")).toBe(TOKEN);
    expect(nav.replace).not.toHaveBeenCalled();
  });

  it("signs out", async () => {
    render(<SettingsPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Sign out" }));
    expect(localStorage.getItem("relay.token")).toBeNull();
    expect(nav.replace).toHaveBeenCalledWith("/signin");
  });

  it("links to sign-in when the token has expired", async () => {
    api.getUsage.mockRejectedValueOnce(new Error("Sign-in token missing or expired."));
    render(<SettingsPage />);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Sign-in token missing or expired.");
    expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/signin");
  });
});
