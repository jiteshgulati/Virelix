const { test, expect } = require("@playwright/test");
const {
  PASSWORD, apiAccount, csrfHeaders, linkFor, noHorizontalOverflow, signInAs, signInOwner, uiLogin, unique,
} = require("./helpers");

test("authentication shares the decorative Living Silk engine and keeps both panels in place", async ({ page }) => {
  const modules = [];
  page.on("response", (response) => modules.push(new URL(response.url()).pathname));
  await page.addInitScript(() => {
    const clear = CanvasRenderingContext2D.prototype.clearRect;
    window.authSilkFrames = 0;
    CanvasRenderingContext2D.prototype.clearRect = function (...args) {
      if (this.canvas.closest(".vx-auth-aside[data-silk-host]")) window.authSilkFrames++;
      return clear.apply(this, args);
    };
  });

  await page.goto("/login");
  const canvas = page.locator(".vx-auth-aside[data-silk-host] canvas");
  await expect(canvas).toHaveAttribute("aria-hidden", "true");
  await expect(canvas).toHaveCSS("pointer-events", "none");
  await expect(page.locator(".vx-auth-intro[data-silk-clear]")).toContainText("Every connection.");
  expect(modules).toContain("/assets/js/components/virelix-silk.js");
  const form = page.getByRole("button", { name: "Sign in", exact: true });
  await page.evaluate(() => document.fonts.ready);
  const buttonBefore = await form.boundingBox();
  const panel = await canvas.boundingBox();
  await page.mouse.move(panel.x + panel.width * .85, panel.y + panel.height * .23);
  await expect.poll(() => page.evaluate(() => window.authSilkFrames)).toBeGreaterThan(4);
  expect(await form.boundingBox()).toEqual(buttonBefore);

  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.locator("a[href='/register']").click();
  await expect(canvas).toHaveCount(1);
  await expect(page.getByRole("heading", { name: "Create your account" })).toBeVisible();
  await page.setViewportSize({ width: 320, height: 700 });
  await noHorizontalOverflow(page);
});

test("the account menu shows saved themes, keeps keyboard focus and stays within a phone viewport", async ({ page }) => {
  let resumeHistory;
  const historyGate = new Promise((resolve) => { resumeHistory = resolve; });
  await page.route("**/api/history", async (route) => {
    await historyGate;
    await route.continue();
  }, { times: 1 });
  await signInAs(page, unique("account-menu"), "Avery Reed");
  const button = page.getByRole("button", { name: "Avery account menu" });
  const menu = page.locator("[data-account-menu]");
  await expect(button.locator("[data-avatar]")).toHaveText("AR");
  await button.focus();
  const historyLoaded = page.waitForResponse((response) => new URL(response.url()).pathname === "/api/history");
  resumeHistory();
  await historyLoaded;
  await expect(page.locator("[data-recent] .vx-skeleton")).toHaveCount(0);
  await page.keyboard.press("ArrowDown");
  await expect(menu.getByRole("button", { name: "Light theme" })).toBeFocused();
  await expect(menu.getByRole("button", { name: "Light theme" })).toHaveAttribute("aria-pressed", "true");
  await page.keyboard.press("ArrowDown");
  const dark = menu.getByRole("button", { name: "Dark theme" });
  await expect(dark).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(dark).toHaveAttribute("aria-pressed", "true");
  await expect(dark).toBeFocused();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.keyboard.press("Escape");
  await expect(menu).toBeHidden();
  await expect(button).toBeFocused();

  await page.reload();
  await page.setViewportSize({ width: 320, height: 568 });
  await button.click();
  await expect(menu.getByRole("button", { name: "Dark theme" })).toHaveAttribute("aria-pressed", "true");
  const box = await menu.boundingBox();
  expect(box.x).toBeGreaterThanOrEqual(0);
  expect(box.x + box.width).toBeLessThanOrEqual(321);
  expect(box.y + box.height).toBeLessThanOrEqual(569);
  await page.locator(".vx-topbar .crumb").click();
  await expect(menu).toBeHidden();
});

test("password fields stay aligned when validation and strength feedback appear", async ({ page }) => {
  await signInAs(page, unique("password-layout"));
  await page.goto("/settings/account");
  const current = page.getByLabel("Current password", { exact: true });
  const next = page.getByLabel("New password", { exact: true });
  const confirm = page.getByLabel("Confirm new password", { exact: true });
  await page.evaluate(() => document.fonts.ready);
  const originalOffset = (await next.boundingBox()).y - (await current.boundingBox()).y;
  const assertAligned = async () => {
    const a = await next.boundingBox();
    const b = await confirm.boundingBox();
    expect(a.y).toBeCloseTo(b.y, 0);
    expect(a.height).toBeCloseTo(b.height, 0);
    expect(a.width).toBeCloseTo(b.width, 0);
    const [labelA, labelB] = await page.locator('label[for="pw-new"], label[for="pw-confirm"]').evaluateAll((labels) =>
      labels.map((label) => label.getBoundingClientRect().top));
    expect(labelA).toBeCloseTo(labelB, 0);
    expect((await current.boundingBox()).width).toBeGreaterThan(a.width + b.width);
  };
  await assertAligned();
  await current.fill(PASSWORD);
  await next.fill("Stronger-password-87!");
  await confirm.fill("Mismatching-password!");
  await page.getByRole("button", { name: "Update password" }).click();
  await expect(page.getByText("Passwords don't match.")).toBeVisible();
  await expect(page.locator("#account-pw-strength")).toHaveText("Password strength: strong");
  await assertAligned();
  expect((await next.boundingBox()).y - (await current.boundingBox()).y).toBeCloseTo(originalOffset, 0);

  await page.setViewportSize({ width: 390, height: 800 });
  expect((await confirm.boundingBox()).y).toBeGreaterThan((await next.boundingBox()).y);
  await noHorizontalOverflow(page);
  await confirm.fill("Stronger-password-87!");
  await page.getByRole("button", { name: "Update password" }).click();
  await expect(page.getByText("Password updated. Other sessions were signed out.")).toBeVisible();
  await page.getByRole("button", { name: /Notifications/ }).click();
  await expect(page.locator("[data-notifs]").getByText("Password changed", { exact: true })).toBeVisible();
});

test("Owner governance shows the two operational sections and the existing export permissions", async ({ page }) => {
  await signInOwner(page);
  await page.goto("/owner/platform");
  await expect(page.locator("#main h2")).toHaveText(["Privileged-action log", "Search analytics collection"]);
  await expect(page.getByRole("table", { name: "Recent privileged actions" })).toBeVisible();
  await expect(page.getByRole("button", { name: /^Turn collection/ })).toBeVisible();
  await expect(page.getByRole("link", { name: /Export raw usage queries/ })).toHaveAttribute("download", "");
  await expect(page.getByText("Members opted in", { exact: true })).toBeVisible();
  await page.evaluate(() => {
    document.addEventListener("show.bs.modal", (event) => {
      queueMicrotask(() => event.target.querySelector("[data-ok]").click());
    }, { once: true });
  });
  await page.getByRole("button", { name: "Turn collection on" }).click();
  const turnOff = page.getByRole("button", { name: "Turn collection off" });
  await expect(turnOff).toBeVisible();
  await expect(page.locator(".vx-audit-table")).toContainText("Search analytics collection on");
  await turnOff.click();
  await expect(page.getByText("Usage collection is off", { exact: true })).toBeVisible();
  await page.setViewportSize({ width: 320, height: 720 });
  await noHorizontalOverflow(page);
  expect(await page.locator(".vx-audit-scroll").evaluate((el) => el.scrollWidth > el.clientWidth)).toBe(true);
});

test("preferences persist and real role and corpus notices follow the existing recipient policy", async ({ page, browser }) => {
  test.setTimeout(90_000);
  const adminEmail = unique("notified-admin");
  const memberEmail = unique("unrelated-member");
  const adminCtx = await browser.newContext();
  const memberCtx = await browser.newContext();
  try {
    const admin = await adminCtx.newPage();
    const member = await memberCtx.newPage();
    await apiAccount(admin.request, adminEmail, "Notice Test Admin");
    await signInAs(member, memberEmail);
    await signInOwner(page);
    const headers = await csrfHeaders(page.request);
    expect((await page.request.post("/api/owner/invitations", { headers, data: { email: adminEmail } })).ok()).toBe(true);
    await uiLogin(admin, adminEmail);
    await admin.goto(await linkFor(page.request, adminEmail, "invite"));
    await admin.getByRole("button", { name: "Accept invitation" }).click();
    await expect(admin).toHaveURL(/\/admin$/);

    const raw = (title) => ({ ...headers, "Content-Type": "text/plain", "X-Filename": title });
    const upload = async (filename) => {
      const response = await page.request.post("/api/admin/documents", {
        headers: raw(filename), data: Buffer.from("Title: Notification fixture\nCategory: Test\n---\nShared corpus notice fixture."),
      });
      expect(response.status()).toBe(201);
      return (await response.json()).doc_id;
    };
    const docId = await upload(unique("notify-corpus").split("@")[0] + ".txt");
    expect((await page.request.post("/api/admin/documents/remove", { headers, data: { doc_ids: [docId] } })).ok()).toBe(true);

    await admin.getByRole("button", { name: /Notifications/ }).click();
    const adminMenu = admin.locator("[data-notifs]");
    for (const title of ["Admin access granted", "Shared document added", "Shared documents removed"]) {
      await expect(adminMenu.getByText(title, { exact: true })).toBeVisible();
    }
    await adminMenu.getByRole("button", { name: "Mark all read" }).click();
    await expect(admin.getByRole("button", { name: "Notifications", exact: true })).toBeVisible();

    await page.getByRole("button", { name: /Notifications/ }).click();
    await expect(page.locator("[data-notifs]").getByText("Admin invitation accepted", { exact: true }).last()).toBeVisible();
    await expect(page.locator("[data-notifs]").getByText("Shared document added", { exact: true })).toHaveCount(0);

    const corpusNotices = async () => {
      const response = await admin.request.get("/api/notifications");
      return (await response.json()).items.filter((item) => item.kind === "corpus");
    };
    const privateUpload = await page.request.post("/api/attachments", {
      headers: raw("synthetic-private-notice.txt"), data: Buffer.from("Private notification fixture."),
    });
    expect(privateUpload.ok()).toBe(true);
    const { id: attachmentId } = await privateUpload.json();
    expect((await page.request.delete(`/api/attachments/${attachmentId}`, { headers })).ok()).toBe(true);
    expect(await corpusNotices()).toHaveLength(2);

    await admin.goto("/settings/notifications");
    const corpus = admin.getByRole("switch", { name: "Corpus notifications" });
    await corpus.uncheck();
    await expect(admin.getByText("Preference saved.")).toBeVisible();
    await admin.reload();
    await expect(corpus).not.toBeChecked();
    const optedOutDoc = await upload(unique("opted-out").split("@")[0] + ".txt");
    expect((await page.request.post("/api/admin/documents/remove", { headers, data: { doc_ids: [optedOutDoc] } })).ok()).toBe(true);
    expect(await corpusNotices()).toHaveLength(2);

    const memberNotices = await (await member.request.get("/api/notifications")).json();
    expect(memberNotices.items.some((item) => ["role", "corpus"].includes(item.kind))).toBe(false);
    await member.goto("/owner/platform");
    await expect(member.getByRole("heading", { name: "This area is restricted" })).toBeVisible();

    const adminSession = await (await admin.request.get("/api/me")).json();
    const demote = await page.request.post(`/api/owner/admins/${adminSession.id}/remove`, { headers, data: {} });
    expect(demote.ok()).toBe(true);
    await admin.goto("/settings/notifications");
    await expect(corpus).toHaveCount(0);
    await admin.getByRole("button", { name: /Notifications/ }).click();
    await expect(adminMenu.getByText("Admin access removed", { exact: true })).toBeVisible();
  } finally {
    await adminCtx.close();
    await memberCtx.close();
  }
});
