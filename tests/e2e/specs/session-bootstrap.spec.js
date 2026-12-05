const { expect, test } = require("@playwright/test");
const { PASSWORD, apiAccount, unique, uiLogin } = require("./helpers");

test("a delayed anonymous health response cannot displace the registration CSRF cookie", async ({ context, page }) => {
  let release;
  const delayed = new Promise((resolve) => { release = resolve; });
  let received;
  const held = new Promise((resolve) => { received = resolve; });
  await context.route("**/api/health", async (route) => {
    const response = await route.fetch();
    received();
    await delayed;
    await route.fulfill({ response });
  });
  try {
    await page.goto("/assets/js/core/api.js");
    await page.evaluate(() => { window.health = fetch("/api/health"); });
    await held;
    const status = await page.evaluate(async () => {
      const { getSession, post } = await import("/assets/js/core/api.js");
      await getSession();
      const fetchNow = window.fetch.bind(window);
      window.fetch = async (path, options) => {
        if (path === "/api/auth/register") await window.health;
        return fetchNow(path, options);
      };
      window.registration = post("/api/auth/register", {}).catch((error) => [error.status, error.code]);
      return "started";
    });
    expect(status).toBe("started");
    release();
    expect(await page.evaluate(() => window.registration)).toEqual([400, "validation_error"]);
  } finally {
    release();
  }
});

test("fresh tabs share anonymous session initialization without rotating the cookie", async ({ context, page }) => {
  let release;
  const gate = new Promise((resolve) => { release = resolve; });
  let notify;
  const first = new Promise((resolve) => { notify = resolve; });
  let count = 0;
  await context.route("**/api/auth/session", async (route) => {
    if (++count === 1) {
      notify();
      await gate;
    }
    await route.continue();
  });
  try {
    await page.goto("/register", { waitUntil: "domcontentloaded" });
    await first;
    const second = await context.newPage();
    await second.goto("/login", { waitUntil: "domcontentloaded" });
    await expect.poll(async () => {
      return second.evaluate(async () => (await navigator.locks.query()).pending
        .some((lock) => lock.name === "virelix-session-bootstrap"));
    }).toBe(true);
    expect(count).toBe(1);
    release();
    await expect(page.getByRole("heading", { name: "Create your account" })).toBeVisible();
    await expect(second.getByRole("heading", { name: "Sign in" })).toBeVisible();
    const validation = await second.evaluate(async () => {
      const { post } = await import("/assets/js/core/api.js");
      try { await post("/api/auth/register", {}); } catch (error) { return error.code; }
    });
    expect(validation).toBe("validation_error");
  } finally {
    release();
  }
});

test("a stale CSRF response refreshes the session without replaying registration", async ({ page }) => {
  let attempts = 0;
  let sessionReads = 0;
  await page.route("**/api/auth/session", (route) => {
    sessionReads++;
    return route.continue();
  });
  await page.route("**/api/auth/register", (route) => {
    if (++attempts !== 1) return route.continue();
    return route.continue({ headers: { ...route.request().headers(), "x-csrf-token": "A".repeat(32) } });
  });
  await page.goto("/register");
  await page.getByLabel("Full name").fill("Session fixture");
  await page.getByLabel("Email").fill(unique("session-retry"));
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByLabel("Confirm password").fill(PASSWORD);
  await page.getByRole("checkbox", { name: /I agree/ }).check();
  const submit = page.getByRole("button", { name: "Create account" });
  await submit.click();
  await expect(page.getByText("Your session was refreshed. Submit again to continue.")).toBeVisible();
  expect(attempts).toBe(1);
  expect(sessionReads).toBe(2);
  await submit.click();
  await expect(page.getByRole("heading", { name: "Verify your email" })).toBeVisible();
  expect(attempts).toBe(2);
});

test("Google browser-state cookie cannot hide Virelix session and CSRF cookies", async ({ context, page, baseURL }) => {
  await context.addCookies([{ name: "g_state", value: '{"i_l":0,"fixture":"example"}', url: baseURL }]);
  const email = unique("google-state");
  await apiAccount(page.request, email);
  await uiLogin(page, email);
  await page.reload();
  await expect(page.locator("[data-account]")).toBeVisible();
  const result = await page.evaluate(async () => {
    const { post } = await import("/assets/js/core/api.js");
    return post("/api/collections", { name: "Signed-in cookie fixture" });
  });
  expect(result.name).toBe("Signed-in cookie fixture");
});
