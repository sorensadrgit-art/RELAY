import { render, screen, waitFor } from "@testing-library/react";
import { StrictMode } from "react";
import userEvent from "@testing-library/user-event";
import { axe } from "jest-axe";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ listTasks: vi.fn(), cancelTask: vi.fn() }));
vi.mock("@/lib/api", () => api);

import ActivityPage from "./page";

const task = (id: string, state: string, objective: string) => ({
  id,
  state,
  objective,
  revision: 1,
  created_at: "2026-12-23T10:00:00Z",
  updated_at: "2026-12-23T10:00:00Z",
});

describe("ActivityPage", () => {
  beforeEach(() => {
    api.listTasks.mockReset();
    api.cancelTask.mockReset();
  });

  it("lists tasks with a link, a status label and a stop button for live ones", async () => {
    api.listTasks.mockResolvedValue({
      items: [task("a1", "RUNNING", "Find the camp"), task("b2", "VERIFIED", "Find the fee")],
      next_cursor: null,
    });
    const { container } = render(<ActivityPage />);
    expect(await screen.findByRole("link", { name: "Find the camp" })).toHaveAttribute("href", "/task/a1");
    expect(screen.getByText("Working")).toBeInTheDocument();
    expect(screen.getByText("Verified")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /^Stop/ })).toHaveLength(1);
    expect(await axe(container)).toHaveNoViolations();
  });

  it("filters to running tasks and marks the pressed filter", async () => {
    api.listTasks.mockResolvedValue({
      items: [task("a1", "RUNNING", "Find the camp"), task("b2", "VERIFIED", "Find the fee")],
      next_cursor: null,
    });
    render(<ActivityPage />);
    await screen.findByText("Find the fee");
    await userEvent.click(screen.getByRole("button", { name: "Running" }));
    expect(screen.getByRole("button", { name: "Running" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "All" })).toHaveAttribute("aria-pressed", "false");
    expect(screen.queryByText("Find the fee")).not.toBeInTheDocument();
    expect(screen.getByText("Find the camp")).toBeInTheDocument();
  });

  it("stops a live task", async () => {
    api.listTasks.mockResolvedValue({ items: [task("a1", "RUNNING", "Find the camp")], next_cursor: null });
    api.cancelTask.mockResolvedValue({ state: "CANCEL_REQUESTED", acknowledged_at: "2026-12-23T10:00:01Z" });
    render(<ActivityPage />);
    await userEvent.click(await screen.findByRole("button", { name: /^Stop/ }));
    expect(api.cancelTask).toHaveBeenCalledWith("a1");
    await waitFor(() => expect(screen.getByText("Stopping")).toBeInTheDocument());
  });

  it("shows a queued task as cancelled when the stop is final at once", async () => {
    api.listTasks.mockResolvedValue({ items: [task("a1", "QUEUED", "Find the camp")], next_cursor: null });
    api.cancelTask.mockResolvedValue({ state: "CANCELLED", acknowledged_at: "2026-12-23T10:00:01Z" });
    render(<ActivityPage />);
    await userEvent.click(await screen.findByRole("button", { name: /^Stop/ }));
    await waitFor(() => expect(screen.getByText("Cancelled")).toBeInTheDocument());
    expect(screen.queryByText("Stopping")).not.toBeInTheDocument();
  });

  it("loads the next page when there is a cursor", async () => {
    api.listTasks
      .mockResolvedValueOnce({ items: [task("a1", "VERIFIED", "First")], next_cursor: "c1" })
      .mockResolvedValueOnce({ items: [task("b2", "VERIFIED", "Second")], next_cursor: null });
    render(<ActivityPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Load more" }));
    expect(api.listTasks).toHaveBeenLastCalledWith({ cursor: "c1" });
    expect(await screen.findByText("Second")).toBeInTheDocument();
    expect(screen.getByText("First")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Load more" })).not.toBeInTheDocument();
  });

  it("shows the empty state and the error state", async () => {
    api.listTasks.mockResolvedValueOnce({ items: [], next_cursor: null });
    const { unmount } = render(<ActivityPage />);
    expect(await screen.findByText(/No tasks yet/)).toBeInTheDocument();
    unmount();
    api.listTasks.mockRejectedValueOnce(new Error("Sign-in token missing or expired."));
    render(<ActivityPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Sign-in token missing or expired.");
  });
});

const RUNNING_TASK = task("11111111-0000-4000-8000-000000000001", "RUNNING", "Compare two art classes");

describe("ActivityPage under StrictMode", () => {
  it("lists each task once even when the load effect runs twice", async () => {
    api.listTasks.mockResolvedValue({ items: [RUNNING_TASK], next_cursor: null });
    render(
      <StrictMode>
        <ActivityPage />
      </StrictMode>,
    );
    await screen.findByRole("link", { name: RUNNING_TASK.objective });
    expect(screen.getAllByRole("link", { name: RUNNING_TASK.objective })).toHaveLength(1);
  });
});
