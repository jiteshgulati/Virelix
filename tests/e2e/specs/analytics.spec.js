// Search analytics dashboard: real figures, controls, exports, downloads, access and layouts.
const { test, expect } = require("@playwright/test");
const { unique, signInAs, signInOwner, csrfHeaders, apiAccount, uiLogin, linkFor, noHorizontalOverflow } = require("./helpers");

async function adminPage(page) {
  const owner = page.context().request;
  await apiAccount(owner, "owner@virelix.test", "Platform Owner");
  const email = unique("an-admin");
  await signInAs(page, email, "Ana Analyst");
  const ownerCtx = await page.context().browser().newContext();
  const op = await ownerCtx.newPage();
  await signInOwner(op);
  const headers = await csrfHeaders(op.request);
  await op.request.post("/api/owner/invitations", { headers, data: { email } });
  await page.goto(await linkFor(page.request, email, "invite"));
  await page.getByRole("button", { name: "Accept invitation" }).click();
  await expect(page).toHaveURL(/\/admin$/);
  return { ownerCtx, op };
}

test.describe("Search analytics", () => {
  test("benchmark trace: collect, read figures, filter, sort, export and download", async ({ page }) => {
    const { ownerCtx } = await adminPage(page);
    await page.goto("/admin/analytics");
    await expect(page.getByRole("heading", { level: 1, name: "Search analytics" })).toBeVisible();
    await page.getByRole("button", { name: "View benchmark trace" }).click();
    await expect(page).toHaveURL(/dataset=benchmark/);
    const collect = page.getByRole("button", { name: "Collect benchmark trace" }).first();
    await collect.click();
    await expect(page.getByText(/Benchmark trace collected: \d+ searches/)).toBeVisible();

    const figures = page.locator(".vx-figures .figure");
    const searches = Number((await figures.first().innerText()).replace(/,/g, ""));
    expect(searches).toBeGreaterThanOrEqual(78);                          // 26 queries × 3, at least
    await expect(figures.nth(1)).toHaveText(/^\d+\.\d%$/);
    await expect(figures.nth(2)).toHaveText(/ms$/);
    const firstTerm = page.locator("table:has(caption:text('Top searched terms')) tbody tr").first();
    await expect(firstTerm.locator(".vx-term")).toHaveText("index");     // "index" is the most-used benchmark term
    await expect(page.locator("img[data-chart]")).toHaveCount(3);
    for (const img of await page.locator("img[data-chart]").all()) {
      await expect.poll(() => img.evaluate((el) => el.complete && el.naturalWidth > 0)).toBeTruthy();
    }
    await expect(page.getByText("Benchmark query classes")).toBeVisible();

    // Period filter changes the URL and the data scope; Clear restores the defaults.
    await page.getByRole("radio", { name: "Last 7 days" }).check();
    await expect(page).toHaveURL(/range=7d/);
    await expect(page.locator("[data-range-note]")).toContainText("UTC");
    await page.getByRole("radio", { name: "Custom" }).check();
    const today = new Date().toISOString().slice(0, 10);
    await page.locator("input[name=from]").fill(today);
    await page.locator("input[name=to]").fill(today);
    await page.getByRole("button", { name: "Apply" }).click();
    await expect(page).toHaveURL(new RegExp(`range=custom.*from=${today}`));
    expect(Number((await figures.first().innerText()).replace(/,/g, ""))).toBe(searches);
    await page.getByRole("button", { name: "Refresh" }).click();
    await expect(figures.first()).toHaveText(String(searches));

    // Document-frequency table: sort by term, filter, page.
    const dfTable = page.locator("[data-df-table]");
    await expect(dfTable.locator("tbody tr")).toHaveCount(25);
    await dfTable.getByRole("button", { name: /^Term/ }).click();
    await expect(dfTable.locator("th[aria-sort=ascending]")).toContainText("Term");
    const termsShown = await dfTable.locator("tbody .vx-term").allInnerTexts();
    expect([...termsShown].sort()).toEqual(termsShown);
    await dfTable.getByLabel("Filter terms").fill("index");
    await dfTable.getByRole("button", { name: "Filter", exact: true }).click();
    await expect(dfTable.locator("tbody tr").first().locator(".vx-term")).toContainText("index");
    await dfTable.getByRole("button", { name: "Clear" }).click();
    await dfTable.getByRole("button", { name: "Next" }).click();
    await expect(dfTable.getByText(/page 2 of/)).toBeVisible();

    // CSV export and chart download are real files.
    const [csv] = await Promise.all([page.waitForEvent("download"), page.getByRole("link", { name: "Top terms" }).click()]);
    expect(csv.suggestedFilename()).toMatch(/^virelix-top-terms-benchmark-custom\.csv$/);
    const text = require("fs").readFileSync(await csv.path(), "utf8").replace(/^﻿/, "");
    expect(text.split(/\r?\n/)[0]).toBe("rank,term,frequency,queries,share");
    expect(text).toContain("1,index,");
    const [png] = await Promise.all([page.waitForEvent("download"), page.getByRole("link", { name: "Download PNG" }).first().click()]);
    expect(png.suggestedFilename()).toMatch(/\.png$/);
    const bytes = require("fs").readFileSync(await png.path());
    expect(bytes.subarray(0, 4).toString("latin1")).toBe("\x89PNG");

    await page.getByRole("button", { name: "Clear filters" }).click();
    await expect(page).not.toHaveURL(/range=|dataset=/);
    await ownerCtx.close();
  });

  test("members are refused, the Owner can open it, keyboard and themes work", async ({ page, browser }) => {
    await signInAs(page, unique("an-member"), "Mo Member");
    await page.goto("/admin/analytics");
    await expect(page.getByText("This area is restricted")).toBeVisible();
    const denied = await page.request.get("/api/admin/analytics/summary");
    expect(denied.status()).toBe(403);
    expect((await page.request.get("/api/admin/analytics/charts/latency")).status()).toBe(403);

    const ctx = await browser.newContext();
    const owner = await ctx.newPage();
    await signInOwner(owner);
    await owner.getByRole("link", { name: "Search analytics" }).click();
    await expect(owner).toHaveURL(/\/admin\/analytics$/);
    await expect(owner.locator(".vx-figures")).toBeVisible();
    // Keyboard: the period radio group moves with arrow keys and reloads the data.
    await owner.locator("input[name=range][value='30d']").focus();
    await owner.keyboard.press("ArrowRight");
    await expect(owner).toHaveURL(/range=all/);
    for (const theme of ["dark", "oled"]) {
      const headers = await csrfHeaders(owner.request);
      await owner.request.patch("/api/me/prefs", { headers, data: { theme } });
      await owner.goto("/admin/analytics?dataset=benchmark");
      await expect(owner.locator("html")).toHaveAttribute("data-theme", theme);
      await expect(owner.locator(".vx-figures")).toBeVisible();
    }
    const headers = await csrfHeaders(owner.request);
    await owner.request.patch("/api/me/prefs", { headers, data: { theme: "light" } });
    await ctx.close();
  });

  test("phone layout has no horizontal overflow", async ({ browser }) => {
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 } });
    const page = await ctx.newPage();
    await apiAccount(page.request, "owner@virelix.test", "Platform Owner");
    await uiLogin(page, "owner@virelix.test");
    await page.goto("/admin/analytics?dataset=benchmark&range=all");
    await expect(page.locator(".vx-figures")).toBeVisible();
    await page.waitForLoadState("networkidle");
    await noHorizontalOverflow(page);
    await ctx.close();
  });
});
