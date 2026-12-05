const { test, expect } = require("@playwright/test");
const { signInAs, unique, csrfHeaders } = require("./helpers");

test("Home uses one clear control and opens the file picker from an icon with a focus tooltip", async ({ page }) => {
  await signInAs(page, unique("silk-search"));
  const hero = page.locator("[data-silk-host]");
  await expect(hero.getByRole("heading")).toHaveText("Find what matters.Go deeper.");
  await expect(hero.locator("canvas")).toHaveAttribute("aria-hidden", "true");
  const input = hero.getByRole("searchbox");
  const clear = hero.getByRole("button", { name: "Clear search", includeHidden: true });
  await expect(clear).toHaveCount(1);
  await expect(clear).toBeHidden();
  await input.fill("inverted index");
  await expect(clear).toBeVisible();
  await clear.click();
  await expect(input).toHaveValue("");
  await expect(input).toBeFocused();
  await expect(clear).toBeHidden();

  const attach = hero.getByRole("button", { name: "Attach files" });
  await attach.focus();
  await expect(page.getByRole("tooltip")).toHaveText("Attach files");
  const chooser = page.waitForEvent("filechooser");
  await page.keyboard.press("Enter");
  expect((await chooser).isMultiple()).toBe(true);
});

test("retrieval panel shows the response timing and term contributions for the displayed document", async ({ page }) => {
  await signInAs(page, unique("retrieval-panel"));
  const response = page.waitForResponse((r) => new URL(r.url()).pathname === "/api/search" && r.ok());
  await page.goto("/search?q=inverted%20index");
  const data = await (await response).json();
  const first = data.results[0];
  const panel = page.getByRole("complementary", { name: "How results rank" });
  await expect(panel.getByText("Retrieval", { exact: true })).toBeVisible();
  await expect(panel.locator(".vx-rank-stats dd").last()).toHaveText(String(data.response_time_ms));
  await expect(panel.locator("[data-contribution-title]")).toHaveText(first.title);
  await expect(panel.locator("[data-contribution-score]")).toHaveText(String(first.score));
  for (const [term, count] of Object.entries(first.term_frequencies)) {
    const meter = panel.getByRole("meter", { name: `${term} contribution to score` });
    expect(await meter.evaluate((el) => el.value)).toBeCloseTo(count / first.score * 100);
  }
  await page.locator(".vx-result h3 a").first().click();
  const evidence = page.getByRole("region", { name: "Search matches" });
  await expect(evidence.getByText("Raw score")).toBeVisible();
  await expect(evidence.locator(".total dd")).toHaveText(String(first.score));
  const history = await (await page.request.get("/api/history")).json();
  expect(history.items.filter((item) => item.query === data.query)).toHaveLength(1);
  await page.goto("/search?q=zzzzsilkunmatched");
  await expect(panel.getByText("Term contributions are unavailable for this result set.")).toBeVisible();
  await expect(panel.getByRole("meter")).toHaveCount(0);
});

test("Living Silk reacts to pointer motion, settles for reduced motion, and stops on navigation", async ({ page }) => {
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.addInitScript(() => {
    const paint = CanvasRenderingContext2D.prototype.clearRect;
    window.silkPaints = 0;
    CanvasRenderingContext2D.prototype.clearRect = function (...args) {
      if (this.canvas.closest("[data-silk-host]")) window.silkPaints++;
      return paint.apply(this, args);
    };
  });
  await signInAs(page, unique("silk-lifecycle"));
  await page.emulateMedia({ reducedMotion: "no-preference" });
  const canvas = page.locator("[data-silk-host] canvas");
  const bounds = await canvas.boundingBox();
  await page.mouse.move(bounds.x + bounds.width * .75, bounds.y + bounds.height * .2);
  await expect.poll(() => page.evaluate(() => window.silkPaints)).toBeGreaterThan(4);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.waitForTimeout(150);
  const still = await page.evaluate(() => window.silkPaints);
  await page.waitForTimeout(180);
  expect(await page.evaluate(() => window.silkPaints)).toBe(still);

  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.getByRole("link", { name: "Search history", exact: true }).first().click();
  await expect(canvas).toHaveCount(0);
  const exited = await page.evaluate(() => window.silkPaints);
  await page.waitForTimeout(160);
  expect(await page.evaluate(() => window.silkPaints)).toBe(exited);
  await page.getByRole("link", { name: "Home", exact: true }).first().click();
  await expect(canvas).toHaveCount(1);
  await expect.poll(() => page.evaluate(() => window.silkPaints)).toBeGreaterThan(exited);
  expect(errors).toEqual([]);
});

test("appearance preferences keep the monochrome brand and the chosen theme on refresh", async ({ page }) => {
  await signInAs(page, unique("redesign-theme"));
  const headers = await csrfHeaders(page.request);
  const prefs = await page.request.patch("/api/me/prefs", { headers, data: { theme: "oled", accent: "ochre", sidebar: "collapsed" } });
  expect(prefs.ok()).toBe(true);
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "oled");
  await expect(page.locator("html")).toHaveAttribute("data-accent", "ochre");
  await expect(page.locator(".vx-sidebar .wordmark-compact")).toBeVisible();
  await expect(page.locator(".vx-sidebar .wordmark-inverse")).toBeHidden();
});

test("ranked search recovers after a network interruption", async ({ page }) => {
  await signInAs(page, unique("search-recovery"));
  const searchRequest = (url) => url.pathname === "/api/search";
  await page.route(searchRequest, (route) => route.abort());
  await page.goto("/search?q=inverted%20index");
  const error = page.getByRole("alert").filter({ hasText: "Couldn't load this." });
  await expect(error).toContainText("Can't reach the Virelix server.");
  await page.unroute(searchRequest);
  await error.getByRole("button", { name: "Try again" }).click();
  await expect(page.locator(".vx-result").first()).toBeVisible();
  await expect(error).toHaveCount(0);
});
