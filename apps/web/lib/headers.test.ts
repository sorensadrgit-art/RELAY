import { describe, expect, it } from "vitest";

import nextConfig from "../next.config";

describe("next config", () => {
  it("sends the security headers on every page", async () => {
    const [rule] = await nextConfig.headers!();
    expect(rule!.source).toBe("/:path*");
    const sent = Object.fromEntries(rule!.headers.map((h) => [h.key, h.value]));
    expect(sent["Content-Security-Policy"]).toContain("frame-ancestors 'none'");
    expect(sent["Content-Security-Policy"]).toContain("object-src 'none'");
    expect(sent["X-Content-Type-Options"]).toBe("nosniff");
    expect(sent["Referrer-Policy"]).toBe("no-referrer");
    expect(sent["Permissions-Policy"]).toContain("microphone=(self)"); // push to talk
    expect(nextConfig.poweredByHeader).toBe(false);
  });
});
