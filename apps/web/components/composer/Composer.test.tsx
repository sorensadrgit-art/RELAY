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
    expect(onSubmit).toHaveBeenCalledWith("soccer camp", "https://fixture.example/", []);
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

describe("Composer with screenshots", () => {
  it("passes uploaded artifact ids to onSubmit", async () => {
    const art = {
      id: "11111111-0000-4000-8000-000000000001",
      media_type: "image/png",
      byte_size: 1000,
      width: 10,
      height: 10,
      created_at: "2026-12-23T10:00:00Z",
      expires_at: "2026-12-24T10:00:00Z",
    };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(art), { status: 201 })));
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    render(<Composer onSubmit={onSubmit} disabled={false} />);
    await userEvent.upload(
      screen.getByLabelText("Add a screenshot (optional)"),
      new File([new Uint8Array(10)], "s.png", { type: "image/png" }),
    );
    await screen.findByText(/PNG · /);
    await userEvent.type(screen.getByLabelText("What do you need to find?"), "soccer camp{Enter}");
    expect(onSubmit).toHaveBeenCalledWith("soccer camp", undefined, [art.id]);
    vi.unstubAllGlobals();
  });
});
