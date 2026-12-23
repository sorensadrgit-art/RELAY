import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { Composer } from "./Composer";

describe("Composer", () => {
  it("disables submit while the objective is empty", async () => {
    render(<Composer onSubmit={vi.fn()} disabled={false} />);
    const button = screen.getByRole("button", { name: "Find it" });
    expect(button).toBeDisabled();
    await userEvent.type(screen.getByLabelText("What do you need to find?"), "soccer camp");
    expect(button).toBeEnabled();
  });

  it("submits once on Enter and passes the optional page address", async () => {
    let release!: () => void;
    const onSubmit = vi.fn(() => new Promise<void>((r) => (release = r)));
    render(<Composer onSubmit={onSubmit} disabled={false} />);
    await userEvent.type(screen.getByLabelText("Page address (optional)"), "https://fixture.example/");
    await userEvent.type(screen.getByLabelText("What do you need to find?"), "soccer camp{Enter}{Enter}");
    expect(onSubmit).toHaveBeenCalledTimes(1);
    expect(onSubmit).toHaveBeenCalledWith("soccer camp", "https://fixture.example/");
    release();
  });

  it("shows a submit error inline and keeps the text", async () => {
    const onSubmit = vi.fn().mockRejectedValue(new Error("API unreachable"));
    render(<Composer onSubmit={onSubmit} disabled={false} />);
    await userEvent.type(screen.getByLabelText("What do you need to find?"), "soccer camp{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("API unreachable");
    expect(screen.getByLabelText("What do you need to find?")).toHaveValue("soccer camp");
  });
});
