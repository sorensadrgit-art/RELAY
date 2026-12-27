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

describe("TaskPage stop failures", () => {
  beforeEach(() => {
    api.getTask.mockReset().mockResolvedValue(TASK);
    api.listEvents.mockReset().mockResolvedValue([ev(1, "task.received"), ev(2, "task.running")]);
    api.cancelTask.mockReset();
  });

  it("a failed stop shows its own error and retry, never the load's Try again (REV-MC F5/N3)", async () => {
    api.cancelTask.mockRejectedValue(new Error("Not acknowledged"));
    await act(async () => {
      render(<TaskPage params={Promise.resolve({ id: "t1" })} />);
    });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Stop" }));
    // The cancel failure has its own alert and its own retry action.
    expect(await screen.findByRole("alert")).toHaveTextContent("Not acknowledged");
    expect(screen.getByRole("button", { name: "Try stopping again" })).toBeInTheDocument();
    // The load-retry button must NOT appear: the initial load succeeded.
    expect(screen.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument();

    // Retrying the stop re-issues cancelTask (not a reload of task/events).
    api.cancelTask.mockResolvedValue({ state: "CANCEL_REQUESTED" });
    await user.click(screen.getByRole("button", { name: "Try stopping again" }));
    await waitFor(() => expect(api.cancelTask).toHaveBeenCalledTimes(2));
    // A successful stop clears the cancel error.
    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
  });

  it("a failed initial load keeps showing Try again, separate from stop errors", async () => {
    api.getTask.mockRejectedValue(new Error("load failed"));
    api.cancelTask.mockResolvedValue({ state: "CANCEL_REQUESTED" });
    await act(async () => {
      render(<TaskPage params={Promise.resolve({ id: "t1" })} />);
    });
    const user = userEvent.setup();
    // Only the load error and its retry exist; no cancel error, no stop retry.
    expect(await screen.findByRole("alert")).toHaveTextContent("load failed");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Try stopping again" })).not.toBeInTheDocument();
  });
});
