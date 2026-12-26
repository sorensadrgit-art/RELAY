import { expect, test, type Page } from "@playwright/test";

// Visual evidence at the spec's widths (§5). The API is mocked with fixture-shaped
// responses so this runs without a database; the real slice is find.spec.ts.
const OUT = "../../docs/evidence/plan3";
const WIDTHS = [320, 390, 768, 1024, 1440];
const TASK = {
  id: "8d3a2f3e-0000-4000-8000-000000000042",
  state: "PARTIAL",
  objective: "Find the summer soccer program for my 8 year old in Philadelphia",
  revision: 7,
  created_at: "2026-12-23T15:00:00Z",
  updated_at: "2026-12-23T15:00:06Z",
  saved: false,
};
const RUNNING = { ...TASK, id: "8d3a2f3e-0000-4000-8000-000000000043", state: "RUNNING", objective: "Compare two after-school art classes near Fishtown", saved: false };
const RECEIPT = {
  status: "PARTIAL",
  confirmed: [
    { field: "program_name", value: "Summer Soccer Skills Camp", evidence_id: "e1", kind: "text", url: "https://fixture.example/", retrieved_at: "2026-12-23T15:00:03Z" },
    { field: "age_range", value: "ages 7–9", evidence_id: "e1", kind: "text", url: "https://fixture.example/", retrieved_at: "2026-12-23T15:00:03Z" },
    { field: "registration_period", value: "March 1, 2026 – April 15, 2026", evidence_id: "e1", kind: "date", url: "https://fixture.example/", retrieved_at: "2026-12-23T15:00:03Z" },
    { field: "location", value: "Fairmount Park, Field 3", evidence_id: "e1", kind: "text", url: "https://fixture.example/", retrieved_at: "2026-12-23T15:00:03Z" },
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
  { seq: 4, type: "task.step", at: "2026-12-23T15:00:03Z", payload: { seq: 1, text: "Read source page: fixture.example" } },
  { seq: 5, type: "task.verifying", at: "2026-12-23T15:00:05Z", payload: {} },
  { seq: 6, type: "task.partial", at: "2026-12-23T15:00:06Z", payload: { status: "PARTIAL", receipt: RECEIPT } },
];
const SAVED = { items: [{ task_id: TASK.id, objective: TASK.objective, status: "PARTIAL", saved_at: "2026-12-23T15:10:00Z" }], next_cursor: null };
const PREFS = { reduced_motion: false, high_contrast: false, large_text: false };
const USAGE = { period_start: "2026-12-01T00:00:00Z", tasks_created: 3, tasks_verified: 2, tool_actions: 12, est_cost_cents: 45, tasks_today: 0, limits: { active_tasks: 3, tool_actions: 200, cost_cap_cents: 500, daily_tasks: null } };

async function mockApi(page: Page) {
  // JWT-shaped so the Settings profile shows an account id; never verified (API is mocked).
  await page.addInitScript((t) => localStorage.setItem("relay.token", t), "eyJhbGciOiJFUzI1NiJ9.eyJzdWIiOiAiOGQzYTJmM2UtMDAwMC00MDAwLTgwMDAtMDAwMDAwMDAwMDA3In0.c2ln");
  await page.route((u) => u.pathname === "/v1/tasks", (r) =>
    r.request().method() === "POST" ? r.fulfill({ json: TASK, status: 202 }) : r.fulfill({ json: { items: [RUNNING, TASK], next_cursor: null } }),
  );
  await page.route(`**/v1/tasks/${TASK.id}`, (r) => r.fulfill({ json: TASK }));
  await page.route(`**/v1/tasks/${TASK.id}/events**`, (r) => {
    const after = Number(new URL(r.request().url()).searchParams.get("after") ?? 0);
    const items = EVENTS.filter((e) => e.seq > after);
    return r.fulfill({ json: { items, next_after: items.at(-1)?.seq ?? after } });
  });
  await page.route((u) => u.pathname === "/v1/saved", (r) => r.fulfill({ json: SAVED }));
  await page.route("**/v1/preferences", (r) => r.fulfill({ json: PREFS }));
  await page.route("**/v1/usage", (r) => r.fulfill({ json: USAGE }));
}

const noOverflow = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);

// Controls under 44 CSS px (spec §5). Links inside running text are WCAG 2.5.8's inline exception.
const smallTargets = (page: Page) =>
  page.evaluate(() =>
    [...document.querySelectorAll<HTMLElement>("button, input, select, textarea, nav a")]
      .filter((el) => el.getBoundingClientRect().width > 0 && el.getBoundingClientRect().height < 44)
      .map((el) => `${el.tagName} ${el.id || el.textContent?.trim().slice(0, 20)} ${Math.round(el.getBoundingClientRect().height)}px`),
  );

const ROUTES: [string, string, (page: Page) => Promise<void>][] = [
  ["home", "/", (p) => expect(p.getByRole("button", { name: "Find it" })).toBeDisabled()],
  ["task-partial", `/task/${TASK.id}`, (p) => expect(p.getByRole("row", { name: /fee/i })).toContainText("Not published")],
  ["activity", "/activity", (p) => expect(p.getByRole("link", { name: RUNNING.objective })).toBeVisible()],
  ["saved", "/saved", (p) => expect(p.getByRole("link", { name: TASK.objective })).toBeVisible()],
  ["settings", "/settings", (p) => expect(p.getByText("200 actions, $5.00")).toBeVisible()],
];

for (const width of WIDTHS) {
  test(`screens at ${width}`, async ({ page }) => {
    await page.setViewportSize({ width, height: width < 768 ? 844 : 900 });
    await mockApi(page);
    for (const [name, path, ready] of ROUTES) {
      await page.goto(path);
      await ready(page);
      expect(await noOverflow(page), `${path} overflows at ${width}`).toBe(true);
      expect(await smallTargets(page), `${path} targets under 44 px at ${width}`).toEqual([]);
      await page.screenshot({ path: `${OUT}/${name}-${width}.jpg`, type: "jpeg", quality: 60 });
    }
    if (width === 1440) {
      // Review Focus 2: Settings with large text at 200 % zoom still fits and keeps 44 px targets.
      await page.goto("/settings");
      await page.getByText("200 actions, $5.00").waitFor();
      await page.evaluate(() => {
        document.documentElement.dataset.text = "large";
        document.documentElement.style.zoom = "2";
      });
      expect(await noOverflow(page), "settings overflows at 200 % zoom").toBe(true);
      expect(await smallTargets(page), "settings targets under 44 px at 200 % zoom").toEqual([]);
    }
  });
}
