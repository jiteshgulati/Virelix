// Search telemetry from the browser: one event per intentional submission, none for paging, sorting,
// filtering or reloading, and nothing at all without the Owner switch and the member's opt-in.
const { test, expect } = require("@playwright/test");
const { unique, signInAs, signInOwner, csrfHeaders } = require("./helpers");

async function rawEvents(ownerPage) {
  const r = await ownerPage.request.get("/api/owner/analytics/export/raw.csv?dataset=usage");
  expect(r.ok()).toBeTruthy();
  const lines = (await r.text()).replace(/^﻿/, "").trim().split(/\r?\n/);
  return lines.slice(1);           // drop the header row
}

async function setCollection(ownerPage, enabled) {
  const headers = await csrfHeaders(ownerPage.request);
  const r = await ownerPage.request.post("/api/owner/analytics/collection", { headers, data: { enabled } });
  expect(r.ok()).toBeTruthy();
}

test.describe("Search telemetry", () => {
  test("submissions are counted once; paging, sorting, filters and reloads are not", async ({ page, browser }) => {
    const ownerCtx = await browser.newContext();
    const owner = await ownerCtx.newPage();
    await signInOwner(owner);
    await setCollection(owner, true);
    const headers = await csrfHeaders(owner.request);
    await owner.request.post("/api/owner/analytics/reset", { headers, data: { dataset: "usage" } });

    await signInAs(page, unique("tele"), "Tess Telemetry");
    await page.goto("/settings/privacy");
    await expect(page.getByText("Recorded", { exact: true })).toBeVisible();
    const toggle = page.getByRole("switch", { name: "Contribute my searches to Search Analytics" });
    await expect(toggle).not.toBeChecked();
    await toggle.check();
    await expect(page.getByText("Preference saved.")).toBeVisible();

    const box = page.getByRole("searchbox", { name: "Search Virelix" });
    await page.goto("/");
    await box.fill('"the"');
    await box.press("Enter");
    await expect(page.locator(".vx-result").first()).toBeVisible();
    await expect.poll(() => rawEvents(owner)).toHaveLength(1);

    await page.getByRole("textbox", { name: "Narrow these results" }).fill("unmatchedrefinement");
    await page.getByRole("button", { name: "Refine" }).click();
    await expect(page.getByRole("heading", { name: "No documents match" })).toBeVisible();
    await page.getByRole("button", { name: "Remove refinement unmatchedrefinement" }).click();
    await expect(page.locator(".vx-result").first()).toBeVisible();
    expect(await rawEvents(owner)).toHaveLength(1);

    await page.getByRole("button", { name: "Page 2" }).click();                 // paging
    await expect(page).toHaveURL(/page=2/);
    await page.locator("[data-sort-btn]").click();                              // sorting
    await page.locator("[data-sort-menu]").getByText("Title A–Z", { exact: true }).click();
    await expect(page).toHaveURL(/sort=title_asc/);
    await expect(page.locator(".vx-result").first()).toBeVisible();
    await page.reload();                                                       // reloading the same entry
    await expect(page.locator(".vx-result").first()).toBeVisible();
    await page.waitForTimeout(300);
    const afterNav = (await rawEvents(owner)).length;
    expect(afterNav).toBe(1);

    await page.getByRole("button", { name: /^Filter/ }).click();
    const panel = page.getByRole("dialog", { name: "Filters" });
    await panel.getByLabel("All terms").check();
    await panel.getByRole("button", { name: "Apply filters" }).click();       // filters
    await expect(page).toHaveURL(/mode=all/);
    await expect(page.locator(".vx-result").first()).toBeVisible();
    await page.reload();
    await expect(page.locator(".vx-result").first()).toBeVisible();
    expect(await rawEvents(owner)).toHaveLength(afterNav);

    const bar = page.getByRole("searchbox", { name: "Search documents" });     // the same query, submitted again
    await bar.fill('"the"');
    await bar.press("Enter");
    await expect.poll(async () => (await rawEvents(owner)).length).toBe(afterNav + 1);

    await setCollection(owner, false);                                        // switched off: nothing more is recorded
    await bar.fill("hash table");
    await bar.press("Enter");
    await expect(page.locator(".vx-result").first()).toBeVisible();
    await page.waitForTimeout(300);
    expect(await rawEvents(owner)).toHaveLength(afterNav + 1);
    await ownerCtx.close();
  });
});
