import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { axe } from "jest-axe";
import { afterEach, describe, expect, it, vi } from "vitest";

const nav = vi.hoisted(() => ({ replace: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => nav }));

import { PRIVACY_URL } from "@/lib/ui";

import SignInPage from "./page";

describe("SignInPage", () => {
  afterEach(() => {
    localStorage.clear();
    nav.replace.mockReset();
  });

  it("says what happens to a request before anyone signs in", () => {
    render(<SignInPage />);
    expect(screen.getByText(/go to Google and Tavily/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Privacy notice" })).toHaveAttribute("href", PRIVACY_URL);
  });

  it("announces the token hint and marks the field invalid", async () => {
    render(<SignInPage />);
    const field = screen.getByLabelText("Development token");
    await userEvent.type(field, "not a token");
    expect(field).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByRole("status")).toHaveTextContent(/three dot-separated parts/);
  });

  it("accepts only a JWT-shaped development token and stores it", async () => {
    const { container } = render(<SignInPage />);
    const button = screen.getByRole("button", { name: "Sign in" });
    expect(button).toBeDisabled();
    const field = screen.getByLabelText("Development token");
    await userEvent.type(field, "not a token");
    expect(button).toBeDisabled();
    expect(screen.getByText(/three dot-separated parts/)).toBeInTheDocument();
    await userEvent.clear(field);
    await userEvent.type(field, "eyJhbGciOiJFUzI1NiJ9.eyJzdWIiOiJ4In0.c2ln");
    expect(button).toBeEnabled();
    expect(await axe(container)).toHaveNoViolations();
    await userEvent.click(button);
    expect(localStorage.getItem("relay.token")).toBe("eyJhbGciOiJFUzI1NiJ9.eyJzdWIiOiJ4In0.c2ln");
    expect(nav.replace).toHaveBeenCalledWith("/");
  });
});
