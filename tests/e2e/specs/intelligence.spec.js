const { test, expect } = require("@playwright/test");
const AxeBuilder = require("@axe-core/playwright").default;
const { signInAs, signInOwner, unique, noHorizontalOverflow } = require("./helpers");

test.use({ launchOptions: { args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"] } });

const caps = { answers: true, research: true, web: true, voice: false, private: true, catalogs: true };
const result = {
  insufficient: false,
  sections: [{ heading: "Main finding", text: "A <b>literal</b> inverted index maps terms to postings.", citations: ["S1"],
    code_example: "postings = {}" }],
  sources: [{ id: "S1", doc_id: "doc-fixture", source: "corpus", title: "Index evidence", excerpt: "A term indexes a posting list." }],
};

test("local search sends no questions to providers and Overview renders cited text safely", async ({ page }) => {
  await signInAs(page, unique("overview"));
  await page.route("**/api/ai/capabilities", (route) => route.fulfill({
    json: { ...caps, answers: false, can_try: { answers: true }, status: { answers: "unverified" } },
  }));
  const submissions = [];
  await page.route("**/api/ai/overview", (route) => {
    submissions.push(route.request().postDataJSON());
    return route.fulfill({ json: result });
  });
  await page.goto("/search?q=inverted%20index");
  await expect(page.locator(".vx-result").first()).toBeVisible();
  await expect(page.getByRole("tab")).toHaveText(["All", "AI Overview", "Web", "Code", "Images"]);
  await page.getByRole("tab", { name: "AI Overview" }).click();
  await expect(page.getByRole("heading", { name: "Document excerpts" })).toBeVisible();
  expect(submissions).toHaveLength(0);
  await page.getByRole("button", { name: "Generate overview" }).click();
  await expect(page.getByText("A <b>literal</b> inverted index maps terms to postings.")).toBeVisible();
  await expect(page.locator("[data-ai-text] b")).toHaveCount(0);
  await page.getByRole("button", { name: "Open source S1" }).click();
  await expect(page.getByText("A term indexes a posting list.")).toBeVisible();
  await expect(page.locator(".vx-ai-references summary")).toBeFocused();
  await page.getByLabel("Ask a follow-up").fill("Can you explain postings?");
  await page.getByRole("button", { name: "Send follow-up" }).click();
  await expect.poll(() => submissions.length).toBe(2);
  expect(submissions[1].topic).toBe("inverted index");
});

test("private document requests ask for consent each time and conversations can be cleared", async ({ page }) => {
  await signInAs(page, unique("private-ai"));
  await page.route("**/api/ai/capabilities", (route) => route.fulfill({ json: caps }));
  await page.route("**/api/attachments", (route) => route.fulfill({
    json: { items: [{ id: "att-test", title: "Private evidence" }] },
  }));
  const calls = [];
  await page.route("**/api/ai/answers", (route) => {
    calls.push(route.request().postDataJSON());
    return route.fulfill({ json: result });
  });
  await page.goto("/answers");
  await page.getByText("Choose specific documents", { exact: true }).click();
  await page.getByRole("button", { name: "Choose private files" }).click();
  await page.getByRole("button", { name: "Private evidence", exact: true }).click();
  await page.getByLabel("Your question").fill("Explain the evidence");
  await page.getByRole("button", { name: "Generate answer", exact: true }).click();
  await expect(page.getByText("Confirm that the external AI service may process the selected private excerpts.")).toBeVisible();
  expect(calls).toHaveLength(0);
  const consent = page.getByRole("checkbox", { name: /Relevant excerpts/ });
  await consent.check();
  await page.getByRole("button", { name: "Generate answer", exact: true }).click();
  await expect(page.getByRole("heading", { name: "AI-generated answer" })).toBeVisible();
  expect(calls[0]).toMatchObject({ private_consent: true, documents: [{ doc_id: "att-test", source: "attachment" }] });
  await expect(consent).not.toBeChecked();
  await page.getByRole("button", { name: "Regenerate" }).click();
  await expect(consent).toBeFocused();
  expect(calls).toHaveLength(1);
  await page.getByRole("button", { name: "New conversation" }).click();
  await expect(page.getByRole("heading", { name: "AI-generated answer" })).toHaveCount(0);
  await page.setViewportSize({ width: 320, height: 720 });
  await noHorizontalOverflow(page);
});

test("external results preserve provider links and an image preview can be dismissed", async ({ page }) => {
  await signInAs(page, unique("external-ai"));
  await page.route("**/api/ai/capabilities", (route) => route.fulfill({ json: caps }));
  await page.route("**/api/ai/external/images", (route) => route.fulfill({ json: { sources: [{
    title: "Index diagram", source: "Wikimedia Commons", url: "https://commons.wikimedia.org/wiki/File:Test.png", creator: "Artist",
    width: 1000, height: 500, license: "CC BY 4.0",
  }] } }));
  await page.goto("/search?q=diagrams&tab=images");
  await page.getByRole("button", { name: "Find images" }).click();
  const preview = page.getByRole("button", { name: "Preview Index diagram" });
  await preview.click();
  const dialog = page.getByRole("dialog", { name: "Index diagram" });
  await expect(dialog.getByRole("link", { name: "Index diagram" })).toHaveAttribute("href", /^https:\/\/commons\.wikimedia\.org/);
  await expect(dialog.getByText("CC BY 4.0")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(preview).toBeFocused();
});

test("research shows live phases and cancels the authenticated job", async ({ page }) => {
  await signInAs(page, unique("research-ai"));
  await page.route("**/api/ai/capabilities", (route) => route.fulfill({ json: caps }));
  await page.route("**/api/ai/research", (route) => route.fulfill({ status: 202, json: { id: "job-fixture" } }));
  let cancelled = false;
  await page.route("**/api/ai/research/job-fixture", (route) => {
    if (route.request().method() === "DELETE") cancelled = true;
    return route.fulfill({ json: { status: cancelled ? "cancelling" : "running", phase: "retrieving" } });
  });
  await page.goto("/research");
  await page.getByLabel("Research question").fill("Compare Boolean retrieval");
  await page.getByRole("button", { name: "Start research" }).click();
  await expect(page.getByText("Retrieving relevant sources…")).toBeVisible();
  await page.getByRole("button", { name: "Cancel research" }).click();
  await expect.poll(() => cancelled).toBe(true);
  await expect(page.getByText("Cancellation requested.")).toBeVisible();
});

test("AI integration settings are scoped to the Owner and pass accessibility scans", async ({ page }) => {
  await signInOwner(page);
  await page.goto("/settings/ai");
  await expect(page.getByRole("heading", { name: "AI service" })).toBeVisible();
  await expect(page.getByText("Groq", { exact: true })).toBeHidden();
  await page.getByText("Provider diagnostics", { exact: true }).click();
  await expect(page.getByText("Groq", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Test connection" })).toBeDisabled();
  const findings = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  expect(findings.violations.filter((violation) => ["serious", "critical"].includes(violation.impact))).toEqual([]);
});

test.describe("Voice recording", () => {
  test("voice requires a recording action, submits WAV, then returns an editable query", async ({ page }) => {
    await signInAs(page, unique("voice-ai"));
    await page.route("**/api/ai/capabilities", (route) => route.fulfill({ json: { ...caps, voice: true } }));
    let upload;
    await page.route("**/api/ai/transcription", (route) => {
      upload = route.request();
      return route.fulfill({ json: { text: "inverted index" } });
    });
    await page.goto("/");
    await page.getByRole("button", { name: "Voice search", exact: true }).click();
    await expect(page.getByText(/An external transcription service turns your recording into text/)).toBeVisible();
    expect(upload).toBeUndefined();
    await page.getByRole("button", { name: "Agree and record" }).click();
    await expect(page.getByText("Recording · 1 / 20 seconds")).toBeVisible();
    await page.getByRole("button", { name: "Stop recording" }).click();
    const field = page.getByRole("searchbox");
    await expect(field).toHaveValue("inverted index");
    await expect(field).toBeFocused();
    await expect(page).toHaveURL(/\/$/);
    expect(upload.headers()["x-virelix-audio-consent"]).toBe("yes");
    const pcm = upload.postDataBuffer();
    expect(pcm.toString("ascii", 0, 4)).toBe("RIFF");
    expect(pcm.readUInt32LE(4)).toBe(pcm.length - 8);
    expect(pcm.toString("ascii", 8, 12)).toBe("WAVE");
    expect(pcm.readUInt32LE(24)).toBe(16000);
    expect(pcm.length).toBeGreaterThan(44);
    await field.fill("inverted index postings");
  });
});

test("AI Answers shares the homepage card lift without changing colours or link targets", async ({ page }) => {
  await signInAs(page, unique("ai-card"));
  await page.route("**/api/ai/capabilities", (route) => route.fulfill({ json: { ...caps, research: true } }));
  await page.goto("/");
  const tiles = page.getByRole("navigation", { name: "Ways to work" });
  const card = tiles.locator(".entry-pair");
  const answer = card.getByRole("link", { name: /AI Answers/ });
  const research = card.getByRole("link", { name: "Research Mode" });
  await expect(answer).toHaveAttribute("href", "/answers");
  await expect(research).toHaveAttribute("href", "/research");
  await expect(card.locator("[data-ai-off]:visible, [data-research-off]:visible")).toHaveCount(0);
  await answer.focus();
  await page.keyboard.press("Tab");
  await expect(research).toBeFocused();
  await research.evaluate((node) => node.blur());
  const styles = (tile) => tile.evaluate((node) => {
    const css = getComputedStyle(node);
    const ink = (selector) => getComputedStyle(node.querySelector(selector)).color;
    return { transform: css.transform, duration: css.transitionDuration, easing: css.transitionTimingFunction,
      colours: [css.backgroundColor, css.color, css.borderTopColor, ink(".name"), ink(".desc"), ink(".entry-icons svg"),
        getComputedStyle(node.querySelector(".entry-icons svg")).stroke],
      shadow: css.boxShadow };
  });
  await card.scrollIntoViewIfNeeded();
  await page.mouse.move(5, 5);
  const rest = await styles(card);
  for (const name of [/Search your files/, /Collections/]) {
    const other = tiles.getByRole("link", { name });
    await other.hover();
    await expect.poll(async () => (await styles(other)).transform).toBe("matrix(1, 0, 0, 1, 0, -2)");
    const current = await styles(other);
    expect([current.duration, current.easing, current.shadow]).toEqual([rest.duration, rest.easing, rest.shadow]);
  }
  await card.hover();
  await expect.poll(async () => (await styles(card)).transform).toBe("matrix(1, 0, 0, 1, 0, -2)");
  expect((await styles(card)).colours).toEqual(rest.colours);
  await page.mouse.move(5, 5);
  await expect.poll(() => styles(card)).toEqual(rest);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await card.hover();
  await expect.poll(async () => (await styles(card)).transform).toBe("none");
});

test("Web and Code present real source fields separately from synthesis and generated examples", async ({ page, context }) => {
  await signInAs(page, unique("native-sources"));
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.route("**/api/ai/capabilities", (route) => route.fulfill({ json: caps }));
  await page.route("**/api/ai/external/web", (route) => route.fulfill({json: {
    answer: "Binary search narrows the search range.", sources: [{ title: "Binary search guide", domain: "docs.python.org",
      url: "https://docs.python.org/3/library/bisect.html", excerpt: "Supports maintaining a sorted list.", date: "2026-01-03" }],
  }}));
  await page.route("**/api/ai/external/code", (route) => route.fulfill({json: { sources: [{
    title: "example/search", language: "Python", license: "MIT", url: "https://github.com/example/search", excerpt: "A search library.",
  }] }}));
  const code = "print('" + "very_long_value_".repeat(14) + "<script>')";
  await page.route("**/api/ai/answers", (route) => route.fulfill({json: {
    ...result, sections: [{ ...result.sections[0], text: "A short answer.\n\n- One finding\n- Another finding",
      code_example: "```python\n" + code + "\n```" }],
  }}));
  await page.goto("/search?q=binary%20search&tab=web");
  await page.getByRole("button", { name: "Search the web" }).click();
  await expect(page.getByRole("heading", { name: "AI-assisted web answer" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Binary search guide" })).toHaveAttribute("href", /docs\.python\.org/);
  await expect(page.getByText("2026-01-03")).toBeVisible();
  await expect(page.getByText(/Groq/)).toHaveCount(0);
  await page.getByRole("tab", { name: "Code" }).click();
  await page.getByRole("button", { name: "Search repositories" }).click();
  await expect(page.getByRole("link", { name: "example/search" })).toHaveAttribute("href", "https://github.com/example/search");
  await expect(page.getByText("MIT", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: /Ask about these repositories/ }).click();
  await expect(page.getByRole("checkbox", { name: "Public repositories" })).toBeChecked();
  await page.getByRole("button", { name: "Generate answer" }).click();
  const article = page.getByRole("article", { name: "AI-generated answer" });
  const sources = article.getByRole("complementary", { name: "Supporting sources" });
  await expect(sources).toBeVisible();
  const [mainBox, asideBox] = await Promise.all([article.locator(".vx-ai-main").boundingBox(), sources.boundingBox()]);
  expect(asideBox.x).toBeGreaterThan(mainBox.x);
  await expect(article.getByText("One finding")).toBeVisible();
  await expect(article.getByText("AI-generated example")).toBeVisible();
  await expect(article.locator("pre code")).toHaveText(code);
  await expect(article.locator("pre script")).toHaveCount(0);
  await page.setViewportSize({ width: 320, height: 750 });
  await noHorizontalOverflow(page);
  const pre = article.getByRole("region", { name: "Example code" });
  expect(await pre.evaluate((node) => node.scrollWidth > node.clientWidth)).toBe(true);
  await article.getByRole("button", { name: "Copy code" }).click();
  await expect.poll(() => page.evaluate(() => navigator.clipboard.readText())).toBe(code);
});
