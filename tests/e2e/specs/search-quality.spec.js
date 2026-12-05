const { test, expect } = require("@playwright/test");
const AxeBuilder = require("@axe-core/playwright").default;
const { csrfHeaders, signInAs, signInOwner, unique, noHorizontalOverflow } = require("./helpers");

test("Search Quality runs actual evaluation and benchmark jobs, filters, downloads and marks stale reports", async ({ page }) => {
  await signInOwner(page);
  await page.goto("/admin/quality");
  await expect(page.getByText(/No evaluation data yet/)).toBeVisible();
  await page.getByRole("button", { name: "Run evaluation" }).click();
  await expect(page.getByText(/Judgments are provisional/)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Per-query results" })).toBeVisible();
  await expect(page.locator(".vx-quality-table tbody tr")).toHaveCount(38);

  await page.getByLabel("Matching mode").selectOption("phrase");
  await expect(page.getByRole("button", { name: "mean reciprocal rank", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "tokenization", exact: true })).toHaveCount(0);
  await page.getByLabel("Sort by").selectOption("precision_at_5");
  await page.getByRole("button", { name: "mean reciprocal rank", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "mean reciprocal rank" });
  await expect(dialog.getByRole("row", { name: /Evaluating Search Quality/ })).toBeVisible();
  await page.setViewportSize({ width: 320, height: 780 });
  const ranked = dialog.getByRole("region", { name: "Ranked documents" });
  expect(await ranked.evaluate((node) => node.scrollWidth <= node.clientWidth)).toBe(true);
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(page.getByRole("button", { name: "mean reciprocal rank", exact: true })).toBeFocused();
  await page.setViewportSize({ width: 1440, height: 900 });

  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download CSV" }).click();
  expect((await download).suggestedFilename()).toBe("virelix-per-query.csv");
  await page.getByRole("button", { name: "Run benchmark" }).click();
  await expect(page.getByRole("heading", { name: "Index performance" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Latency samples" })).toBeVisible();

  const widths = [1440, 1024, 768, 390, 320];
  for (const width of widths) {
    await page.setViewportSize({ width, height: 780 });
    await noHorizontalOverflow(page);
  }
  const scan = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  expect(scan.violations.filter((item) => ["critical", "serious"].includes(item.impact)).map((item) => item.id)).toEqual([]);

  const headers = await csrfHeaders(page.request);
  const upload = await page.request.post("/api/admin/documents", {
    headers: { ...headers, "Content-Type": "text/plain", "X-Filename": "quality-test-extra.txt" },
    data: "Title: Search quality fixture\nCategory: Tests\n---\nAdditional document for stale checks.",
  });
  expect(upload.ok()).toBeTruthy();
  const doc = await upload.json();
  try {
    await page.getByRole("button", { name: "Refresh results" }).click();
    await expect(page.getByText(/saved evaluation is stale/)).toBeVisible();
    await expect(page.getByRole("button", { name: "Run evaluation" })).toBeDisabled();
  } finally {
    expect((await page.request.post("/api/admin/documents/remove", { headers, data: { doc_ids: [doc.doc_id] } })).ok()).toBeTruthy();
  }
});

test("Search Quality shows loading and a failed run while preserving dashboard controls", async ({ page }) => {
  await signInOwner(page);
  let resolveGate;
  const wait = new Promise((resolve) => { resolveGate = resolve; });
  await page.route("**/api/admin/quality", async (route) => {
    await wait;
    await route.fulfill({ json: { evaluation: null, benchmark: null, can_run: true, running: null, reason: null,
      last_failure: "The run failed. The previous completed report remains available.", history: [] } });
  }, { times: 1 });
  await page.goto("/admin/quality");
  await expect(page.getByText("Loading Search Quality…")).toBeVisible();
  await expect(page.getByRole("button", { name: "Run evaluation" })).toBeDisabled();
  resolveGate();
  await expect(page.getByText(/The run failed/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Run evaluation" })).toBeEnabled();
});

test("Members cannot access Search Quality data", async ({ page }) => {
  await signInAs(page, unique("quality-member"));
  await page.goto("/admin/quality");
  await expect(page.getByRole("heading", { name: "This area is restricted" })).toBeVisible();
  expect((await page.request.get("/api/admin/quality")).status()).toBe(403);
});
