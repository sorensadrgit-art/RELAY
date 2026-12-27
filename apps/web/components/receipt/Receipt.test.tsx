import { render, screen } from "@testing-library/react";
import { axe } from "jest-axe";
import { describe, expect, it } from "vitest";

import { Receipt } from "./Receipt";
import type { ReceiptData } from "@/lib/receipt";

const partial: ReceiptData = {
  status: "PARTIAL",
  confirmed: [
    {
      field: "program_name",
      value: "Summer Soccer Skills Camp",
      evidence_id: "3f1e0c2a-0000-4000-8000-000000000001",
      kind: "text",
      url: "https://fixture.example/",
      retrieved_at: "2026-12-23T10:00:02Z",
    },
  ],
  uncertain: [],
  missing: [{ field: "fee", value: "Not published" }],
  next_action: { label: "Open source page", url: "https://fixture.example/" },
  blocked_code: null,
};

describe("Receipt", () => {
  it("shows the Partial label with the warning token", () => {
    render(<Receipt receipt={partial} />);
    const status = screen.getByRole("status");
    expect(status).toHaveTextContent("Partial");
    expect(status.className).toContain("text-warning");
  });

  it("lists confirmed facts with a source link and missing facts as Not published", () => {
    render(<Receipt receipt={partial} />);
    const link = screen.getByRole("link", { name: /fixture\.example/ });
    expect(link).toHaveAttribute("href", "https://fixture.example/");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getByRole("row", { name: /fee/i })).toHaveTextContent("Not published");
    expect(document.body.textContent).not.toMatch(/registered/i);
  });

  it("renders the primary action with the exact label", () => {
    render(<Receipt receipt={partial} />);
    const cta = screen.getByRole("link", { name: "Open source page" });
    expect(cta).toHaveAttribute("target", "_blank");
    expect(cta).toHaveAttribute("rel", "noopener noreferrer");
  });

  it("has no axe violations", async () => {
    const { container } = render(<Receipt receipt={partial} />);
    expect(await axe(container)).toHaveNoViolations();
  });
});

describe("Receipt citations from one host", () => {
  it("gives same-host citations distinct accessible names", () => {
    const same: ReceiptData = {
      ...partial,
      confirmed: [
        { ...partial.confirmed[0]!, evidence_id: "3f1e0c2a-0000-4000-8000-000000000001", url: "https://fixture.example/camp" },
        { ...partial.confirmed[0]!, field: "fee", value: "Free", evidence_id: "3f1e0c2a-0000-4000-8000-000000000002", url: "https://fixture.example/fee" },
      ],
      missing: [],
    };
    render(<Receipt receipt={same} />);
    // Visible text may stay short, but assistive tech must tell the links apart.
    expect(screen.getByRole("link", { name: "https://fixture.example/camp" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "https://fixture.example/fee" })).toBeInTheDocument();
  });
});

describe("Receipt on a narrow screen", () => {
  it("renders a hostile unbroken value in full without truncating utilities", () => {
    const long = "X".repeat(200);
    const wide: ReceiptData = {
      ...partial,
      confirmed: [{ ...partial.confirmed[0]!, value: long }],
      missing: [],
    };
    render(<Receipt receipt={wide} />);
    // The whole value must reach the DOM: truncation would hide receipt facts on phones.
    expect(screen.getByRole("row", { name: /program name/i })).toHaveTextContent(long);
    for (const cell of document.querySelectorAll("td")) {
      for (const banned of ["truncate", "line-clamp", "text-ellipsis", "overflow-hidden"]) {
        expect(cell.className.split(/\s+/)).not.toContain(banned);
      }
    }
  });

  it("reaches every link by keyboard with no trap", async () => {
    const { default: userEvent } = await import("@testing-library/user-event");
    render(<Receipt receipt={partial} />);
    const user = userEvent.setup();
    const focused: string[] = [];
    for (let i = 0; i < 10; i++) {
      await user.tab();
      const el = document.activeElement as HTMLElement | null;
      if (!el || el === document.body) break;
      if (el.tagName === "A") focused.push(el.getAttribute("aria-label") ?? el.textContent ?? "");
    }
    // Source citation and the primary action, each exactly once, then focus leaves.
    expect(focused).toEqual(["https://fixture.example/", "Open source page"]);
  });
});

describe("Receipt with a denied destination", () => {
  it("says the destination is not public and never prints the private address", () => {
    const denied: ReceiptData = {
      ...partial,
      confirmed: [],
      uncertain: [
        {
          field: "destination_url",
          value: "http://10.0.0.5/admin",
          evidence_id: "3f1e0c2a-0000-4000-8000-000000000009",
          kind: "url",
          url: null,
          retrieved_at: null,
          reason: "destination not public",
        },
      ],
      next_action: null,
    };
    render(<Receipt receipt={denied} />);
    expect(screen.getByRole("row", { name: /destination url/i })).toHaveTextContent("destination not public");
    expect(screen.queryByText(/10\.0\.0\.5/)).not.toBeInTheDocument();
  });
});
