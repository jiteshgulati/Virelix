const { expect, test } = require("@playwright/test");
const AxeBuilder = require("@axe-core/playwright").default;
const { spawn } = require("node:child_process");
const { createServer } = require("node:net");
const { once } = require("node:events");
const path = require("node:path");
const { apiAccount, PASSWORD } = require("./helpers");

let server;
let base;

test.beforeEach(async ({ request }) => {
  const socket = createServer().listen(0, "127.0.0.1");
  await once(socket, "listening");
  const port = socket.address().port;
  await new Promise((resolve) => socket.close(resolve));
  base = `http://localhost:${port}`;
  server = spawn("python3", [path.resolve(__dirname, "../serve_e2e.py")], {
    env: { ...process.env, E2E_PORT: String(port), E2E_GOOGLE_FIXTURE: "1" }, stdio: "ignore",
  });
  await expect.poll(async () => {
    try { return (await request.get(`${base}/api/health`, { timeout: 500 })).status(); } catch { return 0; }
  }, { timeout: 10000 }).toBe(200);
});

test.afterEach(() => { server?.kill(); });

async function fixture(page, useRealSession = false, callbackMode = "once", scenario = "", deferRender = false) {
  await page.route("https://accounts.google.com/gsi/client", (route) => route.fulfill({
    contentType: "text/javascript",
    body: `window.google = { accounts: { id: {
      initialize(config) { this.config = config; window.gisInitializations = (window.gisInitializations || 0) + 1; },
      renderButton(container, options) {
        const button = document.createElement("button");
        const labels = { signin_with: "Sign in with Google", signup_with: "Sign up with Google" };
        button.type = "button";
        button.textContent = labels[options.text] || "Continue with Google";
        button.dataset.theme = options.theme;
        button.dataset.label = options.text;
        button.dataset.buttonType = options.type;
        button.dataset.size = options.size;
        button.dataset.shape = options.shape;
        button.dataset.logoAlignment = options.logo_alignment;
        button.dataset.requestedWidth = options.width;
        button.addEventListener("click", () => {
          options.click_listener?.();
          if (${callbackMode === "cancel"}) return;
          const credential = ${useRealSession} ? JSON.stringify({ source: "isolated-browser-test", nonce: this.config.nonce,
            scenario: ${JSON.stringify(scenario)},
            padding: "This is a synthetic browser fixture, never a real Google credential" }) : "synthetic-identity-credential";
          if (${callbackMode === "defer"}) {
            window.completeGoogle = () => { this.config.callback({ credential }); this.config.callback({ credential }); };
            return;
          }
          this.config.callback({ credential });
          if (${callbackMode === "duplicate"}) this.config.callback({ credential });
        });
        if (${deferRender}) {
          (window.googleRenders ||= []).push(() => container.append(button));
        } else {
          container.append(button);
        }
      }
    } } };`,
  }));
}

test("official button contract follows the password form and respects responsive appearance", async ({ page }) => {
  await fixture(page);
  for (const width of [1440, 1024, 768, 390, 320]) {
    await page.setViewportSize({ width, height: 850 });
    const response = await page.goto(`${base}/login`);
    expect(response.headers()["content-security-policy"]).toContain("accounts.google.com/gsi/client");
    const nonce = await page.locator('script[src="/assets/js/main.js"]').evaluate((script) => script.nonce);
    expect(response.headers()["content-security-policy"]).toContain(`'nonce-${nonce}'`);
    expect(nonce.length).toBeGreaterThan(20);
    const google = page.getByRole("button", { name: "Continue with Google" });
    await expect(google).toBeVisible();
    await expect(google).toHaveAttribute("data-button-type", "standard");
    await expect(google).toHaveAttribute("data-size", "medium");
    await expect(google).toHaveAttribute("data-label", "continue_with");
    await expect(google).toHaveAttribute("data-shape", "rectangular");
    await expect(google).toHaveAttribute("data-logo-alignment", "center");
    await expect(google).toHaveAttribute("data-theme", "outline");
    const submit = await page.getByRole("button", { name: "Sign in", exact: true }).boundingBox();
    const button = await google.boundingBox();
    expect(button.y).toBeGreaterThan(submit.y + submit.height);
    expect(await google.getAttribute("data-requested-width")).toBe(String(Math.min(400, Math.floor(submit.width))));
    expect(await page.locator("html").evaluate((el) => el.scrollWidth <= innerWidth)).toBe(true);
  }
  await page.emulateMedia({ colorScheme: "dark" });
  await page.getByRole("button", { name: /appearance/i }).click();
  for (const theme of ["Dark", "OLED", "System"]) {
    await page.getByRole("button", { name: `${theme} theme` }).click();
    await expect(page.getByRole("button", { name: "Continue with Google" })).toHaveAttribute("data-theme", "outline_dark");
  }
  const legal = await page.goto(`${base}/privacy`);
  expect(legal.headers()["content-security-policy"]).not.toContain("accounts.google.com");
  await expect(page.getByRole("heading", { name: "Privacy Policy", exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Terms of Service" }).first().click();
  await expect(page.getByRole("heading", { name: "Terms of Service", exact: true })).toBeVisible();
});

test("switching the System appearance keeps the same Google attempt and accepts one callback", async ({ page }) => {
  await fixture(page, false, "defer");
  let challenges = 0;
  let exchanges = 0;
  page.on("request", (request) => {
    if (new URL(request.url()).pathname === "/api/auth/google/challenge") challenges++;
  });
  await page.route("**/api/auth/google", (route) => {
    exchanges++;
    return route.fulfill({ status: 401, json: { error: { code: "fixture", message: "One credential received." } } });
  });
  await page.emulateMedia({ colorScheme: "light" });
  await page.goto(`${base}/login`);
  await page.getByRole("button", { name: /appearance/i }).click();
  await page.getByRole("button", { name: "System theme", exact: true }).click();
  const google = page.getByRole("button", { name: "Continue with Google" });
  await expect(google).toHaveAttribute("data-theme", "outline");
  await google.click();
  await page.evaluate(() => { window.googlePickerMount = document.querySelector(".vx-google-mount"); });
  await page.emulateMedia({ colorScheme: "dark" });
  await expect(google).toHaveAttribute("data-theme", "outline_dark");
  expect(await page.evaluate(() => window.googlePickerMount.isConnected && window.googlePickerMount.inert)).toBe(true);
  await page.emulateMedia({ colorScheme: "light" });
  await expect(google).toHaveAttribute("data-theme", "outline");
  await page.evaluate(() => window.completeGoogle());
  await expect(page.getByText("One credential received.")).toBeVisible();
  expect(await page.evaluate(() => window.gisInitializations)).toBe(1);
  expect(challenges).toBe(1);
  expect(exchanges).toBe(1);
  expect(await page.evaluate(() => window.googlePickerMount.isConnected)).toBe(false);
});

test("rapid theme transitions discard obsolete Google renders without replacing the visible button early", async ({ page }) => {
  await fixture(page, false, "once", "", true);
  let challenges = 0;
  page.on("request", (request) => {
    if (new URL(request.url()).pathname === "/api/auth/google/challenge") challenges++;
  });
  await page.goto(`${base}/login`);
  const google = page.getByRole("button", { name: "Continue with Google" });
  const renders = () => page.evaluate(() => window.googleRenders?.length);
  const finishRender = (index) => page.evaluate((i) => window.googleRenders[i](), index);
  await expect.poll(renders).toBe(1);
  await finishRender(0);
  await expect(google).toHaveAttribute("data-theme", "outline");
  await page.getByRole("button", { name: /appearance/i }).click();
  const choose = (theme) => page.getByRole("button", { name: `${theme} theme`, exact: true }).click();
  await choose("Dark");
  await expect.poll(renders).toBe(2);
  await choose("OLED");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "oled");
  await expect(google).toHaveAttribute("data-theme", "outline");
  expect(await renders()).toBe(2);
  await choose("Light");
  await expect(page.locator("[data-google-button] [inert]")).toHaveCount(0);
  await finishRender(1);
  await expect(google).toHaveCount(1);
  await expect(google).toHaveAttribute("data-theme", "outline");
  expect(await renders()).toBe(2);

  await choose("Dark");
  await expect.poll(renders).toBe(3);
  await finishRender(2);
  await expect(google).toHaveCount(1);
  await expect(google).toHaveAttribute("data-theme", "outline_dark");
  expect(await page.evaluate(() => window.gisInitializations)).toBe(1);
  expect(challenges).toBe(1);
});

test("a first-time Google user on sign-in confirms profile and consent before additional email verification", async ({ page }) => {
  await fixture(page);
  let submitted;
  let consent;
  await page.route("**/api/auth/google", (route) => {
    submitted = route.request().postDataJSON();
    return route.fulfill({ json: { email: "fixture@example.test", name: "Ava Chen", google_step: "terms", ticket: "fixture" }, status: 202 });
  });
  await page.route("**/api/auth/google/continue", (route) => {
    consent = route.request().postDataJSON();
    return route.fulfill({ json: { email: "fixture@example.test", verification: { status: "accepted" } }, status: 202 });
  });
  await page.goto(`${base}/login?next=%2Fcollections`);
  const google = page.getByRole("button", { name: "Continue with Google" });
  await google.click();
  const dialog = page.getByRole("dialog", { name: "Create your account" });
  await expect(dialog.getByRole("link", { name: "Terms of Service" })).toHaveAttribute("href", "/terms");
  await expect(dialog.getByRole("link", { name: "Privacy Policy" })).toHaveAttribute("href", "/privacy");
  await expect(dialog.getByLabel("Full name")).toHaveValue("Ava Chen");
  await expect(dialog.getByLabel("Email", { exact: true })).toHaveValue("fixture@example.test");
  await expect(dialog.getByLabel("Email", { exact: true })).not.toBeEditable();
  await expect(dialog.getByLabel(/password/i)).toHaveCount(0);
  const audit = await new AxeBuilder({ page }).include("#vx-google-onboarding").analyze();
  expect(audit.violations).toEqual([]);
  const proceed = dialog.getByRole("button", { name: "Continue to Virelix" });
  await proceed.click();
  expect(consent).toBeUndefined();
  await dialog.getByRole("checkbox").check();
  await dialog.getByLabel("Full name").fill("Edited Browser Name");
  await proceed.click();
  await expect(page.getByRole("heading", { name: "Check your inbox." })).toBeVisible();
  expect(submitted).toEqual({ intent: "login", credential: "synthetic-identity-credential", remember: false, onboarding: true });
  expect(consent).toEqual({ ticket: "fixture", name: "Edited Browser Name", accept_terms: true });
  await expect(page.getByText("Open the link in the browser you used")).toBeVisible();
});

test("a verified Google callback creates a Virelix session and the same account can sign back in", async ({ page }) => {
  await fixture(page, true);
  await page.goto(`${base}/register`);
  await page.getByRole("checkbox", { name: /I agree/ }).check();
  await page.getByRole("button", { name: "Continue with Google" }).click();
  const confirmation = page.getByRole("dialog", { name: "Create your account" });
  await expect(confirmation.getByLabel("Full name")).toHaveValue("Browser fixture");
  await expect(confirmation.getByRole("checkbox")).not.toBeChecked();
  await confirmation.getByRole("checkbox").check();
  await confirmation.getByRole("button", { name: "Continue to Virelix" }).click();
  await expect(page.getByRole("heading", { name: "Find what matters. Go deeper." })).toBeVisible();
  const session = async () => (await page.request.get(`${base}/api/auth/session`)).json();
  const account = (await session()).user;
  expect(account.google_connected).toBe(true);
  expect(account.has_password).toBe(false);
  expect(account.role).toBe("user");
  await page.goto(`${base}/settings/account`);
  await page.getByLabel("Full name").fill("Customized Workspace Name");
  await page.getByRole("button", { name: "Save profile" }).click();
  await expect.poll(async () => (await session()).user.name).toBe("Customized Workspace Name");
  await page.locator("[data-account]").click();
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(page).toHaveURL(/\/login/);
  expect((await session()).authenticated).toBe(false);
  await page.goto(`${base}/login?next=%2Fcollections`);
  await page.getByRole("button", { name: "Continue with Google" }).click();
  await expect(page.getByRole("heading", { name: "Collections", exact: true })).toBeVisible();
  expect((await session()).user.id).toBe(account.id);
  expect((await session()).user.name).toBe("Customized Workspace Name");
  await expect(confirmation).toHaveCount(0);
});

test("Google profile confirmation fits every appearance and asks for a name only when missing", async ({ page }, testInfo) => {
  await fixture(page);
  let name = "Ava Chen";
  await page.route("**/api/auth/google", (route) => route.fulfill({
    json: { email: "ava.chen@example.test", name, google_step: "terms", ticket: "fixture" }, status: 202,
  }));
  await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });
  for (const [theme, resolved, width] of [["Light", "light", 1440], ["Dark", "dark", 390], ["OLED", "oled", 320], ["System", "dark", 768]]) {
    await page.setViewportSize({ width, height: 850 });
    await page.goto(`${base}/register`);
    await page.getByRole("button", { name: /appearance/i }).click();
    await page.getByRole("button", { name: `${theme} theme`, exact: true }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", resolved);
    await page.getByRole("button", { name: "Continue with Google" }).click();
    const dialog = page.getByRole("dialog", { name: "Create your account" });
    await expect(dialog.getByLabel("Full name")).toHaveValue(name);
    await expect(dialog.getByRole("checkbox")).toBeFocused();
    await expect(dialog).not.toHaveClass(/fade/);
    expect(await dialog.evaluate((node) => node.scrollWidth <= innerWidth)).toBe(true);
    const axe = await new AxeBuilder({ page }).include(".modal").withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(axe.violations).toEqual([]);
    await page.screenshot({ path: testInfo.outputPath(`google-registration-${theme.toLowerCase()}.png`), animations: "disabled" });
    await page.keyboard.press("Escape");
    await expect(dialog).toHaveCount(0);
  }
  name = "";
  await page.reload();
  await page.getByRole("button", { name: "Continue with Google" }).click();
  const nameField = page.getByRole("dialog").getByLabel("Full name");
  await expect(nameField).toHaveValue("");
  await expect(nameField).toBeFocused();
});

test("an existing password account can connect Google from sign-in without opening Settings", async ({ page, playwright }, testInfo) => {
  const setup = await playwright.request.newContext({ baseURL: base });
  const email = "link-fixture@gmail.com";
  try { await apiAccount(setup, email, "Original Workspace"); }
  finally { await setup.dispose(); }
  await fixture(page, true, "once", "link");
  await page.setViewportSize({ width: 320, height: 800 });
  await page.goto(`${base}/login`);
  const google = page.getByRole("button", { name: "Continue with Google" });
  await google.click();
  const dialog = page.getByRole("dialog", { name: "Connect your account" });
  await expect(dialog.getByText("Original Workspace")).toBeVisible();
  await expect(dialog.getByLabel("Email", { exact: true })).not.toBeEditable();
  await expect(dialog.getByRole("link", { name: "Forgot password?" })).toHaveAttribute("href", "/forgot-password");
  const password = dialog.getByLabel("Virelix password");
  await expect(password).toBeFocused();
  await page.screenshot({ path: testInfo.outputPath("google-link-mobile.png"), animations: "disabled" });
  const audit = await new AxeBuilder({ page }).include(".modal").analyze();
  expect(audit.violations).toEqual([]);
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(google).toBeFocused();
  await page.getByRole("button", { name: "Try Google again" }).click();
  await google.click();
  await password.fill("wrong-password");
  await dialog.getByRole("button", { name: "Connect and continue" }).click();
  await expect(dialog.getByText("Your current password is incorrect.")).toBeVisible();
  expect((await (await page.request.get(`${base}/api/auth/session`)).json()).authenticated).toBe(false);
  await password.fill(PASSWORD);
  await password.press("Enter");
  await expect(page.getByRole("heading", { name: "Find what matters. Go deeper." })).toBeVisible();
  const account = (await (await page.request.get(`${base}/api/auth/session`)).json()).user;
  expect(account.name).toBe("Original Workspace");
  expect(account.google_connected).toBe(true);
  expect(account.has_password).toBe(true);
  await page.locator("[data-account]").click();
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await page.goto(`${base}/login?next=https%3A%2F%2Foutside.invalid`);
  await google.click();
  await expect(page).toHaveURL(`${base}/`);
  await expect(dialog).toHaveCount(0);
});

test("Google retry reloads the SDK with a new challenge and ignores a duplicate callback", async ({ page }) => {
  await fixture(page, false, "duplicate");
  const issued = [];
  let exchanges = 0;
  await page.route("**/api/auth/google/challenge", async (route) => {
    const response = await route.fetch();
    issued.push((await response.json()).nonce);
    await route.fulfill({ response });
  });
  await page.route("**/api/auth/google", (route) => {
    const status = ++exchanges === 1 ? 401 : 409;
    return route.fulfill({ status, json: { error: { code: "fixture", message: `Fixture error ${status}` } } });
  });
  await page.goto(`${base}/login`);
  const google = page.getByRole("button", { name: "Continue with Google" });
  await google.click();
  await expect(page.getByText("Fixture error 401")).toBeVisible();
  expect(exchanges).toBe(1);
  await page.getByRole("button", { name: "Try Google again" }).click();
  await google.click();
  await expect(page.getByText("Fixture error 409")).toBeVisible();
  expect(issued.length).toBe(2);
  expect(issued[0] !== issued[1]).toBe(true);
  expect(exchanges).toBe(2);
  expect(await page.evaluate(() => window.gisInitializations)).toBe(1);
});

test("closing the Google picker allows a fresh attempt and registration gets its own SDK", async ({ page }) => {
  await fixture(page, false, "cancel");
  await page.clock.install();
  await page.goto(`${base}/login`);
  await page.getByRole("button", { name: "Continue with Google" }).click();
  await page.clock.fastForward(24001);
  await expect(page.getByRole("button", { name: "Try Google again" })).toBeVisible();
  await page.getByRole("button", { name: /appearance/i }).click();
  await page.getByRole("button", { name: "Dark theme", exact: true }).click();
  await expect(page.getByRole("button", { name: "Try Google again" })).toHaveCount(1);
  await expect(page.locator("[data-google-message]")).toContainText("If you closed the Google window");
  const challenge = page.waitForResponse((response) => response.url().endsWith("/api/auth/google/challenge"));
  await page.getByRole("button", { name: "Try Google again" }).click();
  expect((await challenge).status()).toBe(200);
  await page.getByRole("link", { name: "Create an account" }).click();
  await expect(page.getByRole("button", { name: "Continue with Google" })).toBeVisible();
  expect(await page.evaluate(() => window.gisInitializations)).toBe(1);
});
