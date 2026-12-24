import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { axe } from "jest-axe";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ saveTask: vi.fn(), unsaveTask: vi.fn(), deleteTask: vi.fn() }));
vi.mock("@/lib/api", () => api);
const nav = vi.hoisted(() => ({ replace: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => nav }));

import { TaskActions } from "./TaskActions";

describe("TaskActions", () => {
  beforeEach(() => {
    api.saveTask.mockReset().mockResolvedValue(undefined);
    api.unsaveTask.mockReset().mockResolvedValue(undefined);
    api.deleteTask.mockReset().mockResolvedValue(undefined);
    nav.replace.mockReset();
  });

  it("saves and unsaves; the label carries the state, so no aria-pressed doubles it", async () => {
    const { container } = render(<TaskActions taskId="t1" saved={false} />);
    const save = screen.getByRole("button", { name: "Save" });
    expect(save).not.toHaveAttribute("aria-pressed");
    await userEvent.click(save);
    expect(api.saveTask).toHaveBeenCalledWith("t1");
    await waitFor(() => expect(screen.getByRole("button", { name: "Saved" })).not.toHaveAttribute("aria-pressed"));
    await userEvent.click(screen.getByRole("button", { name: "Saved" }));
    expect(api.unsaveTask).toHaveBeenCalledWith("t1");
    await waitFor(() => expect(screen.getByRole("button", { name: "Save" })).toBeInTheDocument());
    expect(await axe(container)).toHaveNoViolations();
  });

  it("deletes only after a confirm step and then leaves the page", async () => {
    render(<TaskActions taskId="t1" saved={false} />);
    await userEvent.click(screen.getByRole("button", { name: "Delete task" }));
    expect(api.deleteTask).not.toHaveBeenCalled();
    expect(screen.getByText("Delete this task and its receipt?")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Keep" }));
    expect(screen.queryByText("Delete this task and its receipt?")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Delete task" }));
    await userEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(api.deleteTask).toHaveBeenCalledTimes(1);
    expect(api.deleteTask).toHaveBeenCalledWith("t1");
    await waitFor(() => expect(nav.replace).toHaveBeenCalledWith("/activity"));
  });

  it("shows the server message when an action fails", async () => {
    api.saveTask.mockRejectedValueOnce(new Error("Receipt not ready"));
    render(<TaskActions taskId="t1" saved={false} />);
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Receipt not ready");
    expect(screen.getByRole("button", { name: "Save" })).not.toHaveAttribute("aria-pressed");
  });
});
