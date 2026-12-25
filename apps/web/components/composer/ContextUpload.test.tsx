import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { axe } from "jest-axe";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ContextUpload, type Artifact } from "./ContextUpload";

const ART: Artifact = {
  id: "11111111-0000-4000-8000-000000000001",
  media_type: "image/png",
  byte_size: 245760,
  width: 1280,
  height: 720,
  created_at: "2026-12-23T10:00:00Z",
  expires_at: "2026-12-24T10:00:00Z",
};

function Harness({ initial = [] as Artifact[] }) {
  const [artifacts, setArtifacts] = useState<Artifact[]>(initial);
  return <ContextUpload artifacts={artifacts} onChange={setArtifacts} disabled={false} />;
}

const fetchMock = vi.fn();
const png = () => new File([new Uint8Array(1000)], "shot.png", { type: "image/png" });

describe("ContextUpload", () => {
  it("says before the upload that a screenshot is stored but not read yet", () => {
    render(<Harness />);
    const input = screen.getByLabelText("Add a screenshot (optional)");
    expect(input).toHaveAccessibleDescription(/uploaded as soon as you choose it/i);
    expect(input).toHaveAccessibleDescription(/cannot read screenshots yet/i);
  });

  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
  });
  afterEach(() => vi.unstubAllGlobals());

  it("uploads a PNG with its content type and shows a chip, then removes it", async () => {
    fetchMock
      .mockResolvedValueOnce(new Response(JSON.stringify(ART), { status: 201 }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    const { container } = render(<Harness />);
    await userEvent.upload(screen.getByLabelText("Add a screenshot (optional)"), png());
    const chip = await screen.findByText(/PNG · 1280×720 · 240 KB/);
    expect(chip).toBeInTheDocument();
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toMatch(/\/v1\/contexts$/);
    expect(init.method).toBe("POST");
    expect(new Headers(init.headers).get("Content-Type")).toBe("image/png");
    expect(await axe(container)).toHaveNoViolations();
    await userEvent.click(screen.getByRole("button", { name: /Remove/ }));
    await waitFor(() => expect(screen.queryByText(/PNG · 1280×720/)).not.toBeInTheDocument());
    const del = (fetchMock.mock.calls[1] as [Request])[0];
    expect(del.url).toMatch(new RegExp(`/v1/contexts/${ART.id}$`));
    expect(del.method).toBe("DELETE");
  });

  it("refuses an oversized file and a wrong type before any request", async () => {
    render(<Harness />);
    const big = new File([""], "big.png", { type: "image/png" });
    Object.defineProperty(big, "size", { value: 12 * 1024 * 1024 });
    const input = screen.getByLabelText("Add a screenshot (optional)");
    await userEvent.upload(input, big);
    expect(await screen.findByRole("alert")).toHaveTextContent("Uploads are capped at 10 MB.");
    await userEvent.upload(input, new File(["gif"], "a.gif", { type: "image/gif" }), { applyAccept: false });
    expect(await screen.findByRole("alert")).toHaveTextContent("Send a PNG, JPEG or WebP image.");
    expect(fetchMock).not.toHaveBeenCalled();
    expect(screen.queryByRole("listitem")).not.toBeInTheDocument();
  });

  it("shows the server's message when the upload is refused", async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ code: "UNSUPPORTED_CONTEXT_TYPE", message: "Server says no", requestId: "r" }), {
        status: 415,
      }),
    );
    render(<Harness />);
    await userEvent.upload(screen.getByLabelText("Add a screenshot (optional)"), png());
    expect(await screen.findByRole("alert")).toHaveTextContent("Server says no");
    expect(screen.queryByRole("listitem")).not.toBeInTheDocument();
  });

  it("keeps a removal made while another upload is in flight", async () => {
    let release!: (r: Response) => void;
    fetchMock
      .mockImplementationOnce(() => new Promise<Response>((r) => (release = r)))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    render(<Harness initial={[ART]} />);
    await userEvent.upload(screen.getByLabelText("Add a screenshot (optional)"), png());
    await userEvent.click(screen.getByRole("button", { name: /^Remove/ }));
    await waitFor(() => expect(screen.queryByText(/240 KB/)).not.toBeInTheDocument());
    await act(async () => release(new Response(JSON.stringify({ ...ART, id: "22222222-0000-4000-8000-000000000002", byte_size: 2048 }), { status: 201 })));
    await screen.findByText(/2 KB/);
    expect(screen.queryByText(/240 KB/)).not.toBeInTheDocument();
  });

  it("blocks a sixth screenshot", () => {
    render(<Harness initial={Array.from({ length: 5 }, (_, i) => ({ ...ART, id: `${ART.id.slice(0, -1)}${i}` }))} />);
    expect(screen.getByLabelText("Add a screenshot (optional)")).toBeDisabled();
    expect(screen.getByText("Up to 5 screenshots.")).toBeInTheDocument();
  });
});
