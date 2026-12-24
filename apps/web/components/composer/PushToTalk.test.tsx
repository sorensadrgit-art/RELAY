import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { axe } from "jest-axe";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { PushToTalk } from "./PushToTalk";

type Handler = ((e: unknown) => void) | null;
class FakeRecognition {
  static instances: FakeRecognition[] = [];
  continuous = true;
  interimResults = true;
  lang = "";
  onresult: Handler = null;
  onerror: Handler = null;
  onend: Handler = null;
  start = vi.fn();
  stop = vi.fn();
  constructor() {
    FakeRecognition.instances.push(this);
  }
}
const last = () => FakeRecognition.instances.at(-1)!;

describe("PushToTalk", () => {
  beforeEach(() => {
    FakeRecognition.instances = [];
    vi.stubGlobal("SpeechRecognition", FakeRecognition);
  });
  afterEach(() => vi.unstubAllGlobals());

  it("renders nothing when disabled or when the browser has no speech API", () => {
    const { container, rerender } = render(<PushToTalk enabled={false} onTranscript={vi.fn()} onListening={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
    vi.unstubAllGlobals();
    rerender(<PushToTalk enabled onTranscript={vi.fn()} onListening={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("discloses the processor, starts and stops recognition, and hands over final transcripts", async () => {
    const onTranscript = vi.fn();
    const onListening = vi.fn();
    const { container } = render(<PushToTalk enabled onTranscript={onTranscript} onListening={onListening} />);
    expect(screen.getByText(/transcribed by your browser's speech service, not by RELAY/)).toBeInTheDocument();
    const button = screen.getByRole("button", { name: "Start talking" });
    expect(button).not.toHaveAttribute("aria-pressed"); // the label changes, so a pressed state would double it
    expect(await axe(container)).toHaveNoViolations();

    await userEvent.click(button);
    expect(last().start).toHaveBeenCalled();
    expect(last().continuous).toBe(false);
    expect(last().interimResults).toBe(false);
    expect(last().lang).toBe(navigator.language);
    expect(onListening).toHaveBeenLastCalledWith(true);
    expect(screen.getByRole("status")).toHaveTextContent("Listening…");
    expect(screen.getByRole("button", { name: "Stop" })).not.toHaveAttribute("aria-pressed");

    act(() => last().onresult?.({ resultIndex: 0, results: [{ isFinal: true, 0: { transcript: "soccer camp" } }] }));
    expect(onTranscript).toHaveBeenCalledWith("soccer camp");

    await userEvent.click(screen.getByRole("button", { name: "Stop" }));
    expect(last().stop).toHaveBeenCalled();
    act(() => last().onend?.({}));
    expect(onListening).toHaveBeenLastCalledWith(false);
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("falls back to typing when the microphone is refused", async () => {
    render(<PushToTalk enabled onTranscript={vi.fn()} onListening={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "Start talking" }));
    act(() => {
      last().onerror?.({ error: "not-allowed" });
      last().onend?.({});
    });
    expect(screen.getByRole("alert")).toHaveTextContent("Microphone unavailable; type your request instead.");
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });
});
