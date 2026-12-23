import { describe, expect, it } from "vitest";

import { message } from "./api";

describe("message", () => {
  it("shows the server's error envelope message", () => {
    const body = { code: "SENSITIVE_CONTENT", message: "Remove passwords", requestId: "r1" };
    expect(message(body, 422)).toBe("Remove passwords");
  });
  it("falls back to the status when there is no body", () => {
    expect(message(undefined, 500)).toBe("Request failed (500)");
  });
});
