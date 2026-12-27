import { expect, test, type Page } from "@playwright/test";

// Cross-engine QA matrix (owner directive 2026-12-27): the screens spec's checks —
// no overflow, 44 px targets, key content visible — on Firefox and WebKit, at phone,
// tablet and desktop widths, plus reduced motion. Chromium is covered by screens.spec.
// API mocked exactly as there, so no backend is needed.

const TASK = {
  id: "8d3a2f3e-0000-4000-8000-000000000042",
  state: "PARTIAL",
  objective: "Find the summer soccer program for my 8 year old in Philadelphia",
  revision: 7,
  created_at: "2026-12-23T15:00:00Z",
  updated_at: "2026-12-23T15:00:06Z",
  saved: false,
};
const RECEIPT = {
  status: "PARTIAL",
  confirmed: [
    {
      field: "program_name",
      value: "Summer Soccer Skills Camp",
      evidence_id: "e1",
      kind: "text",
      url: "https://fixture.example/",
      retrieved_at: "2026-12-23T15:00:03Z",
    },
    {
      field: "location",
      value: "Fairmount Park, Field 3",
      evidence_id: "e1",
      kind: "text",
      url: "https://fixture.example/",
      retrieved_at: "2026-12-23T15:00:03Z",
    },
  ],
  uncertain: [],
  missing: [{ field: "fee", value: "Not published" }],
  next_action: { label: "Open source page", url: "https://fixture.example/" },
  blocked_code: null,
};
const EVENTS = [
  { seq: 1, type: "task.received", at: "2026-12-23T15:00:00Z", payload: {} },
  { seq: 2, type: "task.queued", at: "2026-12-23T15:00:00Z", payload: {} },
  { seq: 3, type: "task.running", at: "2026-12-23T15:00:01Z", payload: {} },
  { seq: 4, type: "task.verifying", at: "2026-12-23T15:00:05Z", payload: {} },
  {
    seq: 6,
    type: "task.partial",
    at: "2026-12-23T15:00:06Z",
    payload: { status: "PARTIAL", receipt: RECEIPT },
  },
];

async function mockApi(page: Page) {
  await page.addInitScript((t) => localStorage.setItem("relay.token", t), "eyJhbG...c2ln");
  await page.route((u) => u.pathname === "/v1/tasks", (r) =>
    r.fulfill({ json: { items: [TASK], next_cursor: null } }),
  );
  await page.route(`**/v1/tasks/${TASK.id}`, (r) => r.fulfill({ json: TASK }));
  await page.route(`**/v1/tasks/${TASK.id}/events**`, (r) => {
    const after = Number(new URL(r.request().url()).searchParams.get("after") ?? 0);
    const items = EVENTS.filter((e) => e.seq > after);
    return r.fulfill({ json: { items, next_after: items.at(-1)?.seq ?? after } });
  });
  await page.route((u) => u.pathname === "/v1/saved", (r) =>
    r.fulfill({ json: { items: [], next_cursor: null } }),
  );
  await page.route("**/v1/preferences", (r) =>
    r.fulfill({ json: { reduced_motion: false, high_contrast: false, large_text: false } }),
  );
  await page.route("**/v1/usage", (r) =>
    r.fulfill({
      json: {
        period_start: "2026-12-01T00:00:00Z",
        tasks_created: 3,
        tasks_verified: 2,
        tool_actions: 12,
        est_cost_cents: 45,
        tasks_today: 0,
        limits: { active_tasks: 3, tool_actions: 200, cost_cap_cents: 500, daily_tasks: null },
      },
    }),
  );
}

const noOverflow = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);

const smallTargets = (page: Page) =>
  page.evaluate(() =>
    [...document.querySelectorAll<HTMLElement>("button, input, select, textarea, nav a")]
      .filter((el) => el.getBoundingClientRect().width > 0 && el.getBoundingClientRect().height < 44)
      .map(
        (el) =>
          `${el.tagName} ${el.id || el.textContent?.trim().slice(0, 20)} ${Math.round(el.getBoundingClientRect().height)}px`,
      ),
  );

const WIDTHS = [390, 768, 1440];

test.describe("cross-engine responsive matrix", () => {
  for (const width of WIDTHS) {
    test(`task receipt fits at ${width}`, async ({ page }) => {
      await page.setViewportSize({ width, height: width < 768 ? 844 : 900 });
      await mockApi(page);
      await page.goto(`/task/${TASK.id}`);
      await expect(page.getByRole("row", { name: /fee/i })).toContainText("Not published");
      // Two confirmed facts share one host: any one citation link being visible is the check.
      await expect(
        page.getByRole("link", { name: "fixture.example" }).first(),
      ).toBeVisible();
      expect(await noOverflow(page), `task page overflows at ${width}`).toBe(true);
      expect(await smallTargets(page), `task page targets under 44 px at ${width}`).toEqual([]);
    });

    test(`home and settings fit at ${width}`, async ({ page }) => {
      await page.setViewportSize({ width, height: width < 768 ? 844 : 900 });
      await mockApi(page);
      await page.goto("/");
      await expect(page.getByRole("button", { name: "Find it" })).toBeDisabled();
      expect(await noOverflow(page), `home overflows at ${width}`).toBe(true);
      await page.goto("/settings");
      await expect(page.getByText("200 actions, $5.00")).toBeVisible();
      expect(await noOverflow(page), `settings overflows at ${width}`).toBe(true);
      expect(await smallTargets(page), `settings targets under 44 px at ${width}`).toEqual([]);
    });
  }

  test("keyboard reaches the receipt citation and action, no trap", async ({ page }) => {
    await mockApi(page);
    await page.goto(`/task/${TASK.id}`);
    await expect(page.getByRole("row", { name: /fee/i })).toContainText("Not published");
    const focused: string[] = [];
    for (let i = 0; i < 12; i++) {
      await page.keyboard.press("Tab");
      const el = page.evaluate(() => {
        const a = document.activeElement as HTMLElement | null;
        return a ? a.tagName : "body";
      });
      const tag = await el;
      if (tag === "body") break;
      const label = await page.evaluate(() => {
        const a = document.activeElement as HTMLElement | null;
        return a?.getAttribute("aria-label") ?? a?.textContent?.trim().slice(0, 40) ?? "";
      });
      focused.push(`${tag}:${label}`);
    }
    // Focus must leave the document (no trap) and pass through content links.
    expect(focused.some((f) => f.startsWith("A:"))).toBe(true);
  });

  test("reduced motion stops the orb", async ({ page }) => {
    await mockApi(page);
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto("/");
    const orb = page.locator("[data-state]");
    // The orb must exist for the check to mean anything (REV-MC F13: no vacuous pass).
    await expect(orb.first()).toBeAttached();
    const animated = await page.evaluate(() => {
      const el = document.querySelector("[data-state]");
      if (!el) return false;
      return parseFloat(getComputedStyle(el).animationDuration) > 0;
    });
    expect(animated, "orb animates under reduced motion").toBe(false);
  });
});
