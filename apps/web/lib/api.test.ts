import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createTask, message } from "./api";

describe("message", () => {
  it("shows the server's error envelope message", () => {
    const body = { code: "SENSITIVE_CONTENT", message: "Remove passwords", requestId: "r1" };
    expect(message(body, 422)).toBe("Remove passwords");
  });
  it("falls back to the status when there is no body", () => {
    expect(message(undefined, 500)).toBe("Request failed (500)");
  });
});

describe("createTask", () => {
  const keys: string[] = [];
  const answer = vi.fn();
  beforeEach(() => {
    keys.length = 0;
    answer.mockReset();
    vi.stubGlobal("fetch", async (req: Request) => {
      keys.push(req.headers.get("Idempotency-Key")!);
      return answer();
    });
  });
  afterEach(() => vi.unstubAllGlobals());
  const made = () => new Response(JSON.stringify({ id: "t" }), { status: 202 });

  it("repeats the key when the same request is sent again after a lost response", async () => {
    answer.mockRejectedValueOnce(new TypeError("Failed to fetch")).mockImplementation(made);
    await expect(createTask("find it")).rejects.toThrow();
    await createTask("find it");
    expect(keys[1]).toBe(keys[0]);
    await createTask("find it"); // the last one arrived: this is a new task
    expect(keys[2]).not.toBe(keys[0]);
  });

  it("uses a new key when the request changed", async () => {
    answer.mockRejectedValueOnce(new TypeError("Failed to fetch")).mockImplementation(made);
    await expect(createTask("find it")).rejects.toThrow();
    await createTask("find it", "https://a.example/");
    expect(keys[1]).not.toBe(keys[0]);
  });
});
