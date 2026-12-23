import { expect, test } from "@playwright/test";

// Visual evidence at the spec's phone and desktop widths. The API is mocked with
// fixture-shaped responses so this runs without a database; the real slice is
// exercised by find.spec.ts.
const OUT = "../../docs/evidence/plan1";
const TASK = {
  id: "8d3a2f3e-0000-4000-8000-000000000042",
  state: "PARTIAL",
  objective: "Find the summer soccer program for my 8 year old in Philadelphia",
  revision: 7,
  created_at: "2026-12-23T15:00:00Z",
  updated_at: "2026-12-23T15:00:06Z",
};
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

for (const width of [390, 1440]) {
  test(`screens at ${width}`, async ({ page }) => {
    await page.setViewportSize({ width, height: width < 768 ? 844 : 900 });
    await page.addInitScript(() => localStorage.setItem("relay.token", "screens"));
    await page.route("**/v1/tasks", (r) => r.fulfill({ json: TASK, status: 202 }));
    await page.route(`**/v1/tasks/${TASK.id}`, (r) => r.fulfill({ json: TASK }));
    await page.route(`**/v1/tasks/${TASK.id}/events**`, (r) => {
      const after = Number(new URL(r.request().url()).searchParams.get("after") ?? 0);
      const items = EVENTS.filter((e) => e.seq > after);
      return r.fulfill({ json: { items, next_after: items.at(-1)?.seq ?? after } });
    });

    await page.goto("/");
    await expect(page.getByRole("button", { name: "Find it" })).toBeDisabled();
    await page.screenshot({ path: `${OUT}/home-${width}.png`, fullPage: true });

    await page.getByLabel("What do you need to find?").fill(TASK.objective);
    await page.getByRole("button", { name: "Find it" }).click();
    await expect(page.getByRole("status")).toHaveText(/Partial/);
    await expect(page.getByRole("row", { name: /fee/i })).toContainText("Not published");
    await page.screenshot({ path: `${OUT}/task-partial-${width}.png`, fullPage: true });
  });
}
