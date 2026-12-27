import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({
  getTask: vi.fn(),
  listEvents: vi.fn(),
  cancelTask: vi.fn(),
  answerTask: vi.fn(),
  saveTask: vi.fn(),
  unsaveTask: vi.fn(),
  deleteTask: vi.fn(),
}));
vi.mock("@/lib/api", () => api);
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace: vi.fn() }) }));

import TaskPage from "./page";

const TASK = {
  id: "t1",
  state: "RUNNING",
  objective: "Find the camp",
  revision: 2,
  created_at: "2026-12-23T10:00:00Z",
  updated_at: "2026-12-23T10:00:01Z",
  saved: false,
};
const RECEIPT = {
  status: "PARTIAL",
  confirmed: [],
  uncertain: [],
  missing: [{ field: "fee", value: "Not published" }],
  next_action: null,
  blocked_code: null,
};
const ev = (seq: number, type: string, payload: object = {}) => ({ seq, type, at: "2026-12-23T10:00:01Z", payload });

describe("TaskPage", () => {
  beforeEach(() => {
    api.getTask.mockReset().mockResolvedValue(TASK);
    api.listEvents.mockReset();
  });

  it("shows a textual status beside the orb while running, and only the receipt's status afterwards", async () => {
    api.listEvents
      .mockResolvedValueOnce([ev(1, "task.received"), ev(2, "task.running")])
      .mockResolvedValueOnce([ev(3, "task.partial", { status: "PARTIAL", receipt: RECEIPT })])
      .mockResolvedValue([]);
    // The page suspends on `use(params)`: the resolution must commit inside act.
    await act(async () => {
      render(<TaskPage params={Promise.resolve({ id: "t1" })} />);
    });
    expect(await screen.findByRole("status")).toHaveTextContent("Working");
    expect(screen.getByRole("img", { name: "Working" })).toHaveAttribute("data-state", "RUNNING");
    await waitFor(() => expect(screen.getByRole("img", { name: "Partial result" })).toBeInTheDocument(), {
      timeout: 3000,
    });
    const statuses = screen.getAllByRole("status");
    expect(statuses).toHaveLength(1);
    expect(statuses[0]).toHaveTextContent(/Partial/);
  });

  it("hides Stop once cancellation has been requested", async () => {
    api.listEvents
      .mockResolvedValueOnce([ev(1, "task.received"), ev(2, "task.cancel_requested")])
      .mockResolvedValue([]);
    await act(async () => {
      render(<TaskPage params={Promise.resolve({ id: "t1" })} />);
    });
    expect(await screen.findByRole("status")).toHaveTextContent("Stopping");
    expect(screen.queryByRole("button", { name: "Stop" })).not.toBeInTheDocument();
  });

  it("retries the task load from the error alert", async () => {
    api.getTask.mockRejectedValueOnce(new Error("Failed to fetch")).mockResolvedValue(TASK);
    api.listEvents.mockResolvedValue([]);
    await act(async () => {
      render(<TaskPage params={Promise.resolve({ id: "t1" })} />);
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("Failed to fetch");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(api.getTask).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument());
  });

  it("takes the lost-connection message away once an update arrives", async () => {
    api.listEvents
      .mockRejectedValueOnce(new Error("Failed to fetch"))
      .mockResolvedValue([ev(1, "task.received"), ev(2, "task.running")]);
    await act(async () => {
      render(<TaskPage params={Promise.resolve({ id: "t1" })} />);
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("Failed to fetch");
    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument(), { timeout: 3000 });
  });

  it("keeps a textual status when the task ends without a receipt", async () => {
    api.listEvents
      .mockResolvedValueOnce([ev(1, "task.received"), ev(2, "task.running"), ev(3, "task.cancelled", { status: "CANCELLED" })])
      .mockResolvedValue([]);
    await act(async () => {
      render(<TaskPage params={Promise.resolve({ id: "t1" })} />);
    });
    await waitFor(() => expect(screen.getByRole("img", { name: "Cancelled" })).toBeInTheDocument());
    const statuses = screen.getAllByRole("status");
    expect(statuses).toHaveLength(1);
    expect(statuses[0]).toHaveTextContent("Cancelled");
    expect(screen.getByRole("button", { name: "Delete task" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Save/ })).not.toBeInTheDocument();
  });
});
