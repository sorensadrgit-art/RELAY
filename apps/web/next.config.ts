import type { NextConfig } from "next";

// No script-src: Next's inline scripts would need a nonce on every page first.
const HEADERS = {
  "Content-Security-Policy":
    "frame-ancestors 'none'; object-src 'none'; base-uri 'self'; form-action 'self'",
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "no-referrer", // a source site must not learn which task led to it
  "Permissions-Policy": "camera=(), geolocation=(), payment=(), microphone=(self)",
};

const nextConfig: NextConfig = {
  reactStrictMode: true,
  devIndicators: false,
  poweredByHeader: false,
  headers: async () => [
    { source: "/:path*", headers: Object.entries(HEADERS).map(([key, value]) => ({ key, value })) },
  ],
};

export default nextConfig;
