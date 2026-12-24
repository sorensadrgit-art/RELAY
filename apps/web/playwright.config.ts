import { defineConfig } from "@playwright/test";

// The API and worker are started by the caller (CI job or a local shell); only
// the web app is managed here. E2E_TOKEN gates the specs that need the backend.
export default defineConfig({
  testDir: "e2e",
  timeout: 90_000,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: "http://localhost:3000",
    // Playwright defaults to a light OS scheme, which would flip the evidence screenshots
    // to the light token set; the spec's default look is dark.
    colorScheme: "dark",
    trace: "retain-on-failure",
    // Local override to reuse an already-installed Chromium instead of downloading one.
    launchOptions: process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {},
  },
  webServer: {
    command: process.env.CI ? "npm run start" : "npm run dev",
    url: "http://localhost:3000",
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
  },
});
