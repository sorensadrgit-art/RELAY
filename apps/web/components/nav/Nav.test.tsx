import { render, screen } from "@testing-library/react";
import { axe } from "jest-axe";
import { describe, expect, it, vi } from "vitest";

const pathname = vi.hoisted(() => ({ current: "/" }));
vi.mock("next/navigation", () => ({ usePathname: () => pathname.current }));

import { Nav } from "./Nav";

describe("Nav", () => {
  it("renders the four primary destinations in order and marks the current one", () => {
    pathname.current = "/saved";
    render(<Nav />);
    const links = screen.getAllByRole("link");
    expect(links.map((l) => l.textContent)).toEqual(["Home", "Activity", "Saved", "Settings"]);
    expect(links.map((l) => l.getAttribute("href"))).toEqual(["/", "/activity", "/saved", "/settings"]);
    expect(screen.getByRole("link", { name: "Saved" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Home" })).not.toHaveAttribute("aria-current");
  });

  it("renders nothing on the sign-in page, where every destination would bounce back", () => {
    pathname.current = "/signin";
    const { container } = render(<Nav />);
    expect(container).toBeEmptyDOMElement();
  });

  it("treats a task page as part of Home and is axe clean", async () => {
    pathname.current = "/task/abc";
    const { container } = render(<Nav />);
    expect(screen.getByRole("link", { name: "Home" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("navigation", { name: "Main" })).toBeInTheDocument();
    expect(await axe(container)).toHaveNoViolations();
  });
});
