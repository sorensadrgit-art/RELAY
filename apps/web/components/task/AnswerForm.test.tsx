import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { axe } from "jest-axe";
import { describe, expect, it, vi } from "vitest";

import { AnswerForm } from "./AnswerForm";

const QUESTION = "Which city or neighbourhood should I search in?";

describe("AnswerForm", () => {
  it("shows the question and disables submit while the answer is empty", async () => {
    render(<AnswerForm question={QUESTION} onSubmit={vi.fn()} />);
    expect(screen.getByText(QUESTION)).toBeInTheDocument();
    const button = screen.getByRole("button", { name: "Send answer" });
    expect(button).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Your answer"), "Philadelphia");
    expect(button).toBeEnabled();
  });

  it("submits once on Enter with the trimmed answer", async () => {
    let release!: () => void;
    const onSubmit = vi.fn(() => new Promise<void>((r) => (release = r)));
    render(<AnswerForm question={QUESTION} onSubmit={onSubmit} />);
    await userEvent.type(screen.getByLabelText("Your answer"), "  Philadelphia {Enter}{Enter}");
    expect(onSubmit).toHaveBeenCalledTimes(1);
    expect(onSubmit).toHaveBeenCalledWith("Philadelphia");
    release();
  });

  it("shows a rejected submit inline and keeps the text", async () => {
    const onSubmit = vi.fn().mockRejectedValue(new Error("API unreachable"));
    render(<AnswerForm question={QUESTION} onSubmit={onSubmit} />);
    await userEvent.type(screen.getByLabelText("Your answer"), "Philadelphia{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("API unreachable");
    expect(screen.getByLabelText("Your answer")).toHaveValue("Philadelphia");
  });

  it("has no axe violations", async () => {
    const { container } = render(<AnswerForm question={QUESTION} onSubmit={vi.fn()} />);
    expect(await axe(container)).toHaveNoViolations();
  });
});

describe("AnswerForm after a submit", () => {
  it("stays disabled after a successful submit and ignores Enter while composing", async () => {
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    render(<AnswerForm question={QUESTION} onSubmit={onSubmit} />);
    const input = screen.getByLabelText("Your answer");
    await userEvent.type(input, "Philadelphia");
    fireEvent.keyDown(input, { key: "Enter", isComposing: true });
    expect(onSubmit).not.toHaveBeenCalled();
    await userEvent.keyboard("{Enter}");
    expect(onSubmit).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(screen.getByRole("button", { name: /Sent/ })).toBeDisabled());
    await userEvent.keyboard("{Enter}");
    expect(onSubmit).toHaveBeenCalledTimes(1);
  });
});
