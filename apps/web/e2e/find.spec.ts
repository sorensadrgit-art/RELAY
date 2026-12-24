import { expect, test } from "@playwright/test";

// Runs against a real API + worker (fixture web mode) seeded by the caller: see
// the e2e job in .github/workflows/ci.yml. Without E2E_TOKEN there is nothing to talk to.
const TOKEN = process.env.E2E_TOKEN;
const LOCAL = new Set(["localhost", "127.0.0.1", "[::1]"]);

test.skip(!TOKEN, "E2E_TOKEN not set: needs the API and worker running");

test("FIND slice: submit, watch progress, receive a PARTIAL receipt with a source link", async ({ page }) => {
  await page.addInitScript((t) => localStorage.setItem("relay.token", t), TOKEN!);
  const external: string[] = [];
  await page.route("**/*", (route) => {
    const host = new URL(route.request().url()).hostname;
    if (LOCAL.has(host)) return route.continue();
    external.push(route.request().url());
    return route.abort();
  });

  await page.goto("/");
  await page.getByLabel("Page address (optional)").fill("https://fixture.example/");
  await page.getByLabel("What do you need to find?").fill("Find the summer soccer program for my 8 year old in Philadelphia");
  await page.getByRole("button", { name: "Find it" }).click();

  await expect(page).toHaveURL(/\/task\//);
  await expect(page.getByRole("log")).toContainText("Request received", { timeout: 10_000 });
  await expect(page.getByRole("status")).toHaveText(/Partial/, { timeout: 60_000 });
  const sources = page.getByRole("link", { name: "fixture.example" }); // one per confirmed fact
  await expect(sources).toHaveCount(4);
  await expect(sources.first()).toHaveAttribute("href", "https://fixture.example/");
  await expect(page.getByRole("row", { name: /fee/i })).toContainText("Not published");
  await expect(page.getByRole("link", { name: "Open source page" })).toBeVisible();
  await expect(page.locator("body")).not.toContainText(/registered/i);
  expect(external, "the client must only talk to the local API").toEqual([]);
  await page.screenshot({ path: "test-results/find-partial.png", fullPage: true });
});

test("keyboard-only: reach the composer, submit, reach the source link", async ({ page }) => {
  await page.addInitScript((t) => localStorage.setItem("relay.token", t), TOKEN!);
  await page.goto("/");
  for (let i = 0; i < 12 && !(await page.getByLabel("What do you need to find?").evaluate((el) => el === document.activeElement)); i++) {
    await page.keyboard.press("Tab");
  }
  await expect(page.getByLabel("What do you need to find?")).toBeFocused();
  await page.keyboard.type("Find the summer soccer program for my 8 year old in Philadelphia");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/task\//);
  await expect(page.getByRole("status")).toHaveText(/Partial/, { timeout: 60_000 });
  const link = page.getByRole("link", { name: "Open source page" });
  for (let i = 0; i < 40 && !(await link.evaluate((el) => el === document.activeElement)); i++) {
    await page.keyboard.press("Tab");
  }
  await expect(link).toBeFocused();
});
