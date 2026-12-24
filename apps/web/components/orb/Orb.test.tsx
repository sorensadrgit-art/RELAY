import { render, screen } from "@testing-library/react";
import { axe } from "jest-axe";
import { describe, expect, it } from "vitest";

import { Orb, ORB_LABELS, type OrbState } from "./Orb";

describe("Orb", () => {
  it("names every state for assistive tech and exposes it as data-state", () => {
    for (const state of Object.keys(ORB_LABELS) as OrbState[]) {
      const { unmount } = render(<Orb state={state} />);
      const orb = screen.getByRole("img", { name: ORB_LABELS[state] });
      expect(orb).toHaveAttribute("data-state", state);
      unmount();
    }
  });

  it("has a large variant and is axe clean", async () => {
    const { container } = render(<Orb state="IDLE" size="lg" />);
    expect(screen.getByRole("img", { name: "Ready" })).toHaveClass("orb-lg");
    expect(await axe(container)).toHaveNoViolations();
  });

  it("keeps its label when motion is reduced", () => {
    document.documentElement.dataset.motion = "reduce";
    render(<Orb state="RUNNING" />);
    expect(screen.getByRole("img", { name: "Working" })).toHaveAttribute("data-state", "RUNNING");
    delete document.documentElement.dataset.motion;
  });
});
