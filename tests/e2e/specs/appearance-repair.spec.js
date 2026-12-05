const { test, expect } = require("@playwright/test");
const { apiAccount, csrfHeaders, linkFor, signInAs, signInOwner, uiLogin, unique } = require("./helpers");

test("signed-out appearance persists across auth pages and follows System", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "dark" });
  await page.goto("/login");
  const root = page.locator("html");
  const trigger = page.locator("[data-auth-theme]");
  const menu = page.locator("#vx-auth-theme-menu");
  await expect(root).toHaveAttribute("data-theme", "light");
  await trigger.focus();
  await page.keyboard.press("ArrowDown");
  await expect(menu.getByRole("button", { name: "Light theme" })).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await expect(root).toHaveAttribute("data-theme", "dark");
  await expect(menu.getByRole("button", { name: "Dark theme" })).toHaveAttribute("aria-pressed", "true");
  await page.keyboard.press("Escape");
  await expect(trigger).toBeFocused();
  await expect(menu).toBeHidden();

  await page.getByRole("link", { name: "Create an account" }).click();
  await expect(trigger).toHaveAccessibleName(/Dark theme selected/);
  await trigger.click();
  await menu.getByRole("button", { name: "OLED theme" }).click();
  await expect(root).toHaveAttribute("data-theme", "oled");
  await page.reload();
  await expect(root).toHaveAttribute("data-theme", "oled");
  await expect(trigger).toHaveAccessibleName(/OLED theme selected/);

  await page.goto("/forgot-password");
  await trigger.click();
  await menu.getByRole("button", { name: "System theme" }).click();
  await expect(root).toHaveAttribute("data-theme", "dark");
  await page.emulateMedia({ colorScheme: "light" });
  await expect(root).toHaveAttribute("data-theme", "light");
  await expect(trigger).toHaveAccessibleName(/System theme selected/);
});

test("sign-in restores the account's stored theme after a device change", async ({ page }) => {
  const email = unique("auth-theme-owner");
  await signInAs(page, email);
  const headers = await csrfHeaders(page.request);
  await page.request.patch("/api/me/prefs", { headers, data: { theme: "oled" } });
  await page.getByRole("button", { name: /account menu/ }).click();
  await page.getByRole("button", { name: "Sign out" }).click();
  const trigger = page.locator("[data-auth-theme]");
  await trigger.click();
  await page.getByRole("button", { name: "Dark theme" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await uiLogin(page, email);
  await expect(page.locator("html")).toHaveAttribute("data-theme", "oled");
  const actual = (await (await page.request.get("/api/me")).json()).prefs.theme;
  expect(actual).toBe("oled");
});

test("the short desktop sidebar scrolls independently in either width", async ({ page }) => {
  await page.setViewportSize({ width: 1120, height: 490 });
  await signInOwner(page);
  const sidebar = page.locator(".vx-sidebar.desktop");
  const nav = sidebar.getByRole("navigation", { name: "Main navigation" });
  const collapse = sidebar.getByRole("button", { name: "Collapse sidebar" });
  const footer = sidebar.locator(".vx-sidebar-foot");
  const before = await footer.boundingBox();
  await nav.focus();
  await page.keyboard.press("End");
  await expect.poll(() => nav.evaluate((el) => el.scrollTop)).toBeGreaterThan(0);
  expect(await page.evaluate(() => scrollY)).toBe(0);
  expect((await footer.boundingBox()).y).toBeCloseTo(before.y);
  const active = nav.getByRole("link", { name: "Ownership & platform" });
  await active.click();
  await expect(active).toHaveAttribute("aria-current", "page");
  const scrolled = await nav.evaluate((el) => el.scrollTop);
  await nav.getByRole("link", { name: "Admin management" }).click();
  expect(Math.abs(await nav.evaluate((el) => el.scrollTop) - scrolled)).toBeLessThan(40);
  await collapse.click();
  await expect(sidebar.getByRole("button", { name: "Expand sidebar" })).toBeVisible();
  const toggle = await sidebar.getByRole("button", { name: "Expand sidebar" }).boundingBox();
  const head = await sidebar.locator(".vx-sidebar-head").boundingBox();
  expect(toggle.y + toggle.height).toBeLessThanOrEqual(head.y + head.height);
  await expect(footer.getByRole("link", { name: /Account settings/ })).toBeInViewport();
  expect(await nav.evaluate((el) => el.scrollWidth === el.clientWidth)).toBe(true);
  const savedExpanded = page.waitForResponse((response) =>
    response.url().endsWith("/api/me/prefs") && response.request().method() === "PATCH");
  await sidebar.getByRole("button", { name: "Expand sidebar" }).click();
  expect((await savedExpanded).ok()).toBeTruthy();
});

test("short mobile drawer pins the account and respects member and Admin navigation", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 440 });
  await signInOwner(page);
  const admin = unique("drawer-admin");
  await apiAccount(page.request, admin);
  const headers = await csrfHeaders(page.request);
  expect((await page.request.post("/api/owner/invitations", { headers, data: { email: admin } })).ok()).toBeTruthy();
  const invite = await linkFor(page.request, admin, "invite");
  await page.getByRole("button", { name: /account menu/ }).click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await uiLogin(page, admin);
  const open = page.getByRole("button", { name: "Open navigation" });
  await open.click();
  const drawer = page.locator("#vx-drawer");
  await expect(drawer.getByRole("link", { name: "Index management" })).toHaveCount(0);
  await expect(drawer.getByRole("link", { name: "Ownership & platform" })).toHaveCount(0);
  await expect(drawer.locator("[data-sidebar-account]")).toBeInViewport();
  await page.goto(invite);
  await page.getByRole("button", { name: "Accept invitation" }).click();
  await expect(page).toHaveURL(/\/admin$/);
  await open.click();
  const nav = drawer.getByRole("navigation", { name: "Mobile navigation" });
  await expect(nav.getByRole("link", { name: "Index management" })).toBeAttached();
  await expect(nav.getByRole("link", { name: "Ownership & platform" })).toHaveCount(0);
  await expect(drawer.locator("[data-sidebar-account]")).toBeInViewport();
});
