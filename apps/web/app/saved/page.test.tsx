import { render, screen, waitFor } from "@testing-library/react";
import { StrictMode } from "react";
import userEvent from "@testing-library/user-event";
import { axe } from "jest-axe";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ listSaved: vi.fn(), unsaveTask: vi.fn() }));
vi.mock("@/lib/api", () => api);

import SavedPage from "./page";

const item = (task_id: string, objective: string) => ({
  task_id,
  objective,
  status: "VERIFIED",
  saved_at: "2026-12-23T10:00:00Z",
});

describe("SavedPage", () => {
  beforeEach(() => {
    api.listSaved.mockReset();
    api.unsaveTask.mockReset().mockResolvedValue(undefined);
  });

  it("lists saved receipts with links and removes one", async () => {
    api.listSaved.mockResolvedValue({ items: [item("a1", "Find the camp"), item("b2", "Find the fee")], next_cursor: null });
    const { container } = render(<SavedPage />);
    expect(await screen.findByRole("link", { name: "Find the camp" })).toHaveAttribute("href", "/task/a1");
    expect(screen.getAllByText("Verified")).toHaveLength(2);
    expect(await axe(container)).toHaveNoViolations();
    await userEvent.click(screen.getByRole("button", { name: "Remove: Find the camp" }));
    expect(api.unsaveTask).toHaveBeenCalledWith("a1");
    await waitFor(() => expect(screen.queryByText("Find the camp")).not.toBeInTheDocument());
    expect(screen.getByText("Find the fee")).toBeInTheDocument();
  });

  it("shows the empty state and the error state", async () => {
    api.listSaved.mockResolvedValueOnce({ items: [], next_cursor: null });
    const { unmount } = render(<SavedPage />);
    expect(await screen.findByText(/Nothing saved yet/)).toBeInTheDocument();
    unmount();
    api.listSaved.mockRejectedValueOnce(new Error("Sign-in token missing or expired."));
    render(<SavedPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Sign-in token missing or expired.");
  });
});

const SAVED_ITEM = item("11111111-0000-4000-8000-000000000001", "Compare two art classes");

describe("SavedPage under StrictMode", () => {
  it("lists each saved receipt once even when the load effect runs twice", async () => {
    api.listSaved.mockResolvedValue({ items: [SAVED_ITEM], next_cursor: null });
    render(
      <StrictMode>
        <SavedPage />
      </StrictMode>,
    );
    await screen.findByRole("link", { name: SAVED_ITEM.objective });
    expect(screen.getAllByRole("link", { name: SAVED_ITEM.objective })).toHaveLength(1);
  });
});
