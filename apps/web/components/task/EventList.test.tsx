import { render, screen } from "@testing-library/react";
import { axe } from "jest-axe";
import { describe, expect, it } from "vitest";

import { EventList } from "./EventList";

const events = [
  { seq: 3, type: "task.step", at: "2026-12-23T10:00:02Z", payload: { seq: 1, text: "Read source page: fixture.example" } },
  { seq: 1, type: "task.received", at: "2026-12-23T10:00:00Z", payload: {} },
  { seq: 2, type: "task.running", at: "2026-12-23T10:00:01Z", payload: {} },
  { seq: 4, type: "task.heartbeat", at: "2026-12-23T10:00:03Z", payload: {} },
];

describe("EventList", () => {
  it("renders events in seq order without heartbeats", () => {
    render(<EventList events={events} />);
    const items = screen.getAllByRole("listitem").map((li) => li.textContent);
    expect(items).toHaveLength(3);
    expect(items[0]).toContain("Request received");
    expect(items[1]).toContain("Working");
    expect(items[2]).toContain("Read source page: fixture.example");
  });

  it("is a polite live log", () => {
    render(<EventList events={events} />);
    const log = screen.getByRole("log");
    expect(log).toHaveAttribute("aria-live", "polite");
  });

  it("has no axe violations", async () => {
    const { container } = render(<EventList events={events} />);
    expect(await axe(container)).toHaveNoViolations();
  });
});

describe("eventText", () => {
  it("shows the clarification question for task.needs_input", async () => {
    const { eventText } = await import("./EventList");
    const e = { seq: 3, type: "task.needs_input", at: "2026-12-23T10:00:02Z", payload: { question: "Which city?" } };
    expect(eventText(e)).toBe("Which city?");
  });
});
