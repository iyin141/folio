import { expect, test, type Page } from "@playwright/test";

function watchConsole(page: Page) {
  const errors: string[] = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push(String(e)));
  return errors;
}

test("ask flow: routing, passages, streamed answer, citation opens highlighted passage", async ({ page }) => {
  const errors = watchConsole(page);
  await page.goto("/");
  await page.getByRole("button", { name: "Use an example" }).click();
  await page.getByRole("button", { name: "Ask Folio", exact: true }).click();

  // 1. routing cards, chosen ones marked
  const cards = page.getByTestId("routing").locator("article");
  await expect(cards.first()).toBeVisible();
  expect(await cards.count()).toBeGreaterThanOrEqual(3);
  await expect(page.locator('[data-chosen="true"]')).toHaveCount(3);
  await expect(cards.first()).toContainText("Pride and Prejudice");
  await page.screenshot({ path: "screenshots/ask-1-routing.png", fullPage: true });

  // 2. passages with scores; rerank deltas arrive after retrieval
  const passages = page.getByTestId("passages").locator("li");
  await expect(passages.first()).toBeVisible();
  await expect(passages.first()).toContainText(/bm25 [\d.]+/);
  await expect(passages.first()).toContainText(/dense [\d.]+/);
  await expect(passages.first()).toContainText(/fused [\d.]+/);
  await expect(passages.first()).toContainText(/rerank -?[\d.]+/);

  // 3. the answer streams: its text grows between two samples before the run is done
  const answer = page.getByTestId("answer");
  await expect(answer).toContainText("retrieved passages");
  const len1 = (await answer.innerText()).length;
  await expect.poll(async () => (await answer.innerText()).length, { timeout: 10_000 }).toBeGreaterThan(len1);
  await expect(page.locator("section[data-phase]")).toHaveAttribute("data-phase", "done", { timeout: 30_000 });
  await page.screenshot({ path: "screenshots/ask-2-answer.png", fullPage: true });

  // 4. a citation chip opens the reader at the highlighted passage directly (wireframe), on desktop
  const cite = page.getByTestId("citation").first();
  await expect(cite).toBeVisible();
  await cite.click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page).toHaveURL(/\/books\/\d+\?start=\d+&end=\d+/);
  const m = /start=(\d+)&end=(\d+)/.exec(page.url())!;
  const hl = page.getByTestId("highlight");
  await expect(hl).toBeVisible();
  expect((await hl.textContent())!.length).toBe(Number(m[2]) - Number(m[1]));
  await expect(hl).toBeInViewport();
  await page.screenshot({ path: "screenshots/reader.png" });
  expect(errors).toEqual([]);
});

test("ask: compare two methods side by side", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Use an example" }).click();
  await page.getByLabel("Compare with").selectOption("hybrid");
  await page.getByRole("button", { name: "Ask Folio", exact: true }).click();
  await expect(page.locator("section[data-phase]")).toHaveCount(2);
  await expect(page.locator("section[data-phase]").nth(1).getByTestId("answer")).toBeVisible({ timeout: 30_000 });
});

test("leaderboard: sort and failure filter", async ({ page }) => {
  const errors = watchConsole(page);
  await page.goto("/eval");
  const table = page.getByTestId("lb-table");
  await expect(table.locator("tbody tr")).toHaveCount(8);
  const firstMethod = () => table.locator("tbody tr").first().getAttribute("data-method");
  const unsorted = await firstMethod();
  const header = table.getByRole("button", { name: "NarrativeQA F1" });
  await header.click();                                    // ascending
  await expect(table.getByRole("columnheader", { name: /NarrativeQA F1/ })).toHaveAttribute("aria-sort", "ascending");
  const asc = await firstMethod();
  await header.click();                                    // descending
  await expect(table.getByRole("columnheader", { name: /NarrativeQA F1/ })).toHaveAttribute("aria-sort", "descending");
  const desc = await firstMethod();
  expect(asc).toBe("bm25");
  expect(desc).toBe("oracle-book");
  expect(unsorted).toBe("bm25");

  const count = page.getByTestId("fail-count");
  await expect(page.getByTestId("fail-table").locator("tbody tr").first()).toBeVisible();
  const all = await page.getByTestId("fail-table").locator("tbody tr").count();
  await page.getByLabel("Failure type").selectOption("wrong book");
  await expect(count).not.toHaveText(`${all} questions`);
  const labels = await page.getByTestId("fail-table").locator("tbody tr[data-label]").evaluateAll((els) => els.map((e) => e.getAttribute("data-label")));
  expect(labels.length).toBeGreaterThan(0);
  expect(new Set(labels)).toEqual(new Set(["wrong book"]));
  await page.getByRole("button", { name: /Open/ }).first().click();
  await expect(page.getByTestId("trace")).toBeVisible();
  await expect(page.locator("canvas").first()).toBeVisible();   // charts rendered
  await page.screenshot({ path: "screenshots/leaderboard.png", fullPage: true });
  expect(errors).toEqual([]);
});

test("galaxy renders 5000 points on a canvas", async ({ page }) => {
  const errors = watchConsole(page);
  await page.goto("/galaxy");
  const g = page.getByTestId("galaxy");
  await expect(g).toBeVisible();
  await expect(g.locator("canvas")).toBeVisible();
  await expect(g).toHaveAttribute("data-points", "5000");
  await expect(page.getByTestId("gx-count")).toContainText("5,000 books");
  await page.waitForTimeout(800);
  await page.screenshot({ path: "screenshots/galaxy.png" });
  // search narrows and the camera moves
  await page.getByLabel("Find a book or author").fill("austen");
  await expect(g).toHaveAttribute("data-matches", "3");
  await page.waitForTimeout(1000);
  await page.screenshot({ path: "screenshots/galaxy-search.png" });
  expect(errors).toEqual([]);
});

test("galaxy pan stays near 60 fps (informational)", async ({ page }) => {
  await page.goto("/galaxy");
  const g = page.getByTestId("galaxy");
  await expect(g.locator("canvas")).toBeVisible();
  await page.waitForTimeout(500);
  const box = (await g.boundingBox())!;
  // pan while counting frames
  await page.evaluate(() => { (window as unknown as { __f: number }).__f = 0; const t = () => { (window as unknown as { __f: number }).__f++; requestAnimationFrame(t); }; requestAnimationFrame(t); });
  const t0 = Date.now();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  for (let i = 0; i < 120; i++) { await page.mouse.move(box.x + box.width / 2 + Math.sin(i / 10) * 150, box.y + box.height / 2 + Math.cos(i / 10) * 100); await page.waitForTimeout(8); }
  await page.mouse.up();
  const frames = await page.evaluate(() => (window as unknown as { __f: number }).__f);
  const measured = (frames * 1000) / (Date.now() - t0);
  console.log(`galaxy pan fps (headless, software GL likely): ${measured.toFixed(1)}`);
  expect(measured).toBeGreaterThan(10);
});

test("galaxy falls back to a static image on a phone", async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 800 } });
  const page = await ctx.newPage();
  await page.goto("/galaxy");
  await expect(page.getByTestId("galaxy-static")).toBeVisible();
  await expect(page.locator("canvas")).toHaveCount(0);
  await page.screenshot({ path: "screenshots/galaxy-mobile.png" });
  await ctx.close();
});

test("about and mobile layouts have no console errors or horizontal scroll", async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 800 } });
  const page = await ctx.newPage();
  const errors = watchConsole(page);
  for (const [path, shot] of [["/", "mobile-ask"], ["/eval", "mobile-leaderboard"], ["/about", "mobile-about"], ["/books/1342", "mobile-reader"], ["/books", "mobile-books"], ["/galaxy", "mobile-galaxy"]]) {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow, `${path} overflows horizontally`).toBeLessThanOrEqual(0);
    await page.screenshot({ path: `screenshots/${shot}.png` });
  }
  expect(errors).toEqual([]);
  await ctx.close();
});

test("about page; dark is the default and the toggle switches to light and back", async ({ page }) => {
  const errors = watchConsole(page);
  await page.goto("/about");
  await expect(page.getByRole("heading", { name: "About Folio" })).toBeVisible();
  await expect(page.locator("#archify-diagram")).toBeVisible();
  await expect(page.getByText("Barlow Condensed")).toBeVisible();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await page.screenshot({ path: "screenshots/about.png", fullPage: true });
  await page.getByRole("button", { name: /Switch to light/ }).click();
  await expect(page.locator("html")).toHaveClass(/light/);
  await page.goto("/");
  await expect(page.locator("html")).toHaveClass(/light/);   // saved choice survives a reload
  await page.screenshot({ path: "screenshots/ask-light.png" });
  await page.getByRole("button", { name: /Switch to dark/ }).click();
  await expect(page.locator("html")).toHaveClass(/dark/);
  expect(errors).toEqual([]);
});

test("an empty corpus shows empty states, not blank pages or errors", async ({ page, context }) => {
  const errors = watchConsole(page);
  await context.addCookies([{ name: "mock-empty", value: "1", url: `http://localhost:${process.env.PW_PORT ?? 3010}` }]);
  for (const [path, text] of [["/", "The library is empty"], ["/books", "No books yet"], ["/galaxy", "Nothing to map yet"], ["/eval", "No evaluation runs yet"]]) {
    await page.goto(path);
    await expect(page.getByTestId("empty"), path).toContainText(text);
    await expect(page.locator(".err")).toHaveCount(0);
  }
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Ask Folio", exact: true })).toBeDisabled();
  await page.screenshot({ path: "screenshots/empty-ask.png", fullPage: true });
  expect(errors).toEqual([]);
});

test("ask on a phone: a citation opens the passage in a bottom drawer, its link lands on the highlighted passage", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("button", { name: "Use an example" }).click();
  await page.getByRole("button", { name: "Ask Folio", exact: true }).click();
  await expect(page.locator("section[data-phase]")).toHaveAttribute("data-phase", "done", { timeout: 30_000 });
  const cite = page.getByTestId("citation").first();
  await cite.click();
  const sheet = page.getByRole("dialog");
  await expect(sheet).toBeVisible();
  await expect(sheet.getByTestId("sheet-passage")).not.toBeEmpty();
  const box = await sheet.boundingBox();
  expect(box!.y + box!.height).toBeGreaterThan(843);   // sits on the bottom edge
  await page.keyboard.press("Escape");
  await expect(sheet).toBeHidden();
  await cite.click();
  await page.getByRole("link", { name: "Open in the reader" }).click();
  await expect(page).toHaveURL(/\/books\/\d+\?start=\d+&end=\d+/);
  await expect(page.getByTestId("highlight")).toBeVisible();
});
