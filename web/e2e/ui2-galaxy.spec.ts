import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

// UI v2: galaxy, leaderboard and about at 1440 and 390 px. Screenshots go to screenshots/ui2 (gitignored).
function watchConsole(page: Page) {
  const errors: string[] = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push(String(e)));
  return errors;
}
async function axeClean(page: Page) {
  const r = await new AxeBuilder({ page }).analyze();
  const bad = r.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(bad.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).slice(0, 3).join(" | ")}`)).toEqual([]);
}
const noOverflow = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

for (const [name, width, height] of [["1440", 1440, 900], ["390", 390, 800]] as const) {
  test.describe(`pages at ${name}`, () => {
    test.use({ viewport: { width, height } });
    for (const [path, shot, ready] of [["/galaxy", "galaxy", "gx-count"], ["/eval", "eval", "headline"], ["/about", "about", "archify"]] as const) {
      test(`${path}: no errors, no overflow, no serious axe violations`, async ({ page }) => {
        test.setTimeout(90_000);   // 5,000 points on software GL are slow when other workers run too
        const errors = watchConsole(page);
        await page.goto(path);
        if (ready === "archify") await expect(page.locator("#archify-diagram")).toBeVisible();
        else await expect(page.getByTestId(ready)).toBeVisible({ timeout: 30_000 });
        await page.waitForLoadState("networkidle");
        await page.waitForTimeout(shot === "galaxy" ? 1000 : 300);
        expect(await noOverflow(page), "horizontal overflow").toBeLessThanOrEqual(0);
        await page.screenshot({ path: `screenshots/ui2/${shot}-${name}.png`, fullPage: shot !== "galaxy" });
        await axeClean(page);
        expect(errors).toEqual([]);
      });
    }
  });
}

test.describe("galaxy desktop", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("search flies the camera to the matches; a result flies to one book", async ({ page }) => {
    const errors = watchConsole(page);
    await page.goto("/galaxy");
    const g = page.getByTestId("galaxy");
    await expect(g.locator("canvas")).toBeVisible();
    await page.waitForTimeout(800);
    const before = await g.getAttribute("data-camera");
    await page.getByLabel("Find a book or author").fill("austen");
    await expect(g).toHaveAttribute("data-matches", "3");
    await expect(g).not.toHaveAttribute("data-camera", before!);
    await page.waitForTimeout(1000);
    const fitted = await g.getAttribute("data-camera");
    const results = page.getByTestId("gx-results").getByRole("button");
    await expect(results).toHaveCount(3);
    await results.nth(1).click();
    await expect(results.nth(1)).toHaveAttribute("aria-pressed", "true");
    await expect(g).not.toHaveAttribute("data-camera", fitted!);
    await page.screenshot({ path: "screenshots/ui2/galaxy-search-1440.png" });
    expect(errors).toEqual([]);
  });

  test("benchmark toggle, legend isolate and 3D mode", async ({ page }) => {
    const errors = watchConsole(page);
    await page.goto("/galaxy");
    const g = page.getByTestId("galaxy");
    await expect(g.locator("canvas")).toBeVisible();
    await page.getByLabel("NarrativeQA books").check();
    await expect(page.getByTestId("gx-bench")).toContainText("NarrativeQA");
    await page.getByLabel("QuALITY books").check();
    await expect(page.getByTestId("gx-bench")).toContainText("NarrativeQA, QuALITY");
    await page.getByRole("button", { name: "Romance" }).click();
    await expect(page.getByRole("button", { name: "Romance" })).toHaveAttribute("aria-pressed", "true");
    await page.getByRole("button", { name: "3D", exact: true }).click();
    await expect(g).toHaveAttribute("data-mode", "3d");
    await expect(g.locator("canvas")).toBeVisible();
    await page.waitForTimeout(800);
    await page.screenshot({ path: "screenshots/ui2/galaxy-3d-1440.png" });
    await page.getByLabel("Find a book or author").fill("moby");
    await expect(g).toHaveAttribute("data-matches", "1");
    await page.getByRole("button", { name: "2D", exact: true }).click();
    await expect(g).toHaveAttribute("data-mode", "2d");
    expect(errors).toEqual([]);
  });

  test("zoom buttons move the camera; a click locks the inspector with three neighbours", async ({ page }) => {
    const errors = watchConsole(page);
    await page.goto("/galaxy");
    const g = page.getByTestId("galaxy");
    await expect(g.locator("canvas")).toBeVisible();
    await page.waitForTimeout(800);
    const cam = async () => Number((await g.getAttribute("data-camera"))!.split(",")[2]);
    const z0 = await cam();
    await page.getByRole("button", { name: "+ Zoom" }).click();
    await expect.poll(cam).toBeGreaterThan(z0);
    await page.getByRole("button", { name: "Reset camera" }).click();
    await expect.poll(cam).toBeCloseTo(z0, 1);
    await expect(page.getByTestId("gx-inspector")).toHaveCount(0);
    await page.getByLabel("Find a book or author").fill("moby");
    await page.getByTestId("gx-results").getByRole("button").first().click();
    const ins = page.getByTestId("gx-inspector");
    await expect(ins).toContainText("Moby");
    await expect(ins.getByRole("link", { name: "Ask this book →" })).toHaveAttribute("href", /\/\?book=\d+/);
    await expect(ins.getByRole("link", { name: "Open in Reader" })).toBeVisible();
    await expect(ins).toContainText("Nearest on the map");
    await expect(g).not.toHaveAttribute("data-selected", "");
    expect(errors).toEqual([]);
  });

  test("5,000 points render in 2D and 3D without errors", async ({ page, context }) => {
    const errors = watchConsole(page);
    await context.addCookies([{ name: "mock-galaxy-n", value: "5000", url: `http://localhost:${process.env.PW_PORT ?? 3040}` }]);
    await page.goto("/galaxy");
    const g = page.getByTestId("galaxy");
    await expect(g).toHaveAttribute("data-points", "5000");
    await expect(g.locator("canvas")).toBeVisible();
    await page.getByRole("button", { name: "3D", exact: true }).click();
    await expect(g).toHaveAttribute("data-mode", "3d");
    await page.waitForTimeout(1000);
    expect(errors).toEqual([]);
  });

  test("a small mock library renders too (n via cookie)", async ({ page, context }) => {
    await context.addCookies([{ name: "mock-galaxy-n", value: "300", url: `http://localhost:${process.env.PW_PORT ?? 3040}` }]);
    await page.goto("/galaxy");
    await expect(page.getByTestId("galaxy")).toHaveAttribute("data-points", "300");
  });

  test("reduced motion shows the flat picture, with a way to the interactive map", async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto("/galaxy");
    await expect(page.getByTestId("galaxy-static")).toBeVisible();
    await expect(page.locator("canvas")).toHaveCount(0);
    await page.getByRole("button", { name: "Use the interactive map" }).click();
    await expect(page.getByTestId("galaxy").locator("canvas")).toBeVisible();
  });
});

test.describe("galaxy phone", () => {
  test.use({ viewport: { width: 390, height: 800 } });
  test("static picture plus a searchable list of books", async ({ page }) => {
    await page.goto("/galaxy");
    await expect(page.getByTestId("galaxy-static")).toBeVisible();
    await expect(page.locator("canvas")).toHaveCount(0);
    await page.getByLabel("Find a book or author").fill("austen");
    await expect(page.getByTestId("gx-results").getByRole("link")).toHaveCount(3);
  });
});

test.describe("leaderboard", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("headline cards, sort by a column, failure filter, open a trace in the side sheet", async ({ page }) => {
    const errors = watchConsole(page);
    await page.goto("/eval");
    await expect(page.getByTestId("headline").locator(".stat")).toHaveCount(4);
    await expect(page.getByTestId("headline")).toContainText("Top system");
    await expect(page.getByTestId("headline")).toContainText("Evaluated queries");
    const table = page.getByTestId("lb-table");
    const first = () => table.locator("tbody tr").first().getAttribute("data-method");
    await table.getByRole("button", { name: "p50 latency (ms)" }).click();
    await expect(table.getByRole("columnheader", { name: /p50 latency/ })).toHaveAttribute("aria-sort", "ascending");
    const fastest = await first();
    await table.getByRole("button", { name: "p50 latency (ms)" }).click();
    expect(await first()).not.toBe(fastest);
    await page.getByLabel("Token budget").selectOption("2k");
    await expect(table.locator("tbody tr")).toHaveCount(8);
    await page.getByLabel("Token budget").selectOption("4k");

    await expect(table.locator("thead th").first()).toHaveText("Rank");   // wireframe: Rank, then Method
    const row = table.locator("tbody tr").nth(2);
    await row.click();
    await expect(row).toHaveAttribute("data-hl", "true");
    await expect(page.getByText(/highlighted: /)).toBeVisible();
    await page.getByLabel("Failure type").selectOption("reader error");
    await expect(page.getByTestId("fail-table").locator('tbody tr[data-label="reader error"]').first()).toBeVisible();
    const labels = await page.getByTestId("fail-table").locator("tbody tr[data-label]").evaluateAll((els) => els.map((e) => e.getAttribute("data-label")));
    expect(labels.length).toBeGreaterThan(0);
    expect(new Set(labels)).toEqual(new Set(["reader error"]));
    await page.getByTestId("fail-table").getByRole("button", { name: /Open/ }).first().click();
    const sheet = page.getByTestId("sheet");
    await expect(sheet).toBeVisible();
    await expect(sheet.getByTestId("trace")).toContainText("Route to books");
    await page.screenshot({ path: "screenshots/ui2/eval-trace-1440.png" });
    await page.keyboard.press("Escape");
    await expect(sheet).toHaveCount(0);
    expect(errors).toEqual([]);
  });

  test("phone: tables become cards, sort from the select, trace opens", async ({ browser }) => {
    const ctx = await browser.newContext({ viewport: { width: 390, height: 800 } });
    const page = await ctx.newPage();
    await page.goto("/eval");
    const table = page.getByTestId("lb-table");
    await expect(table.locator("thead")).toBeHidden();
    await expect(table.locator("tbody tr").first()).toHaveCSS("display", "block");
    const first = () => table.locator("tbody tr").first().getAttribute("data-method");
    await page.getByLabel("Sort methods by").selectOption("NarrativeQA F1");
    expect(await first()).toBe("oracle-book");
    await page.getByTestId("fail-table").getByRole("button", { name: /Open/ }).first().click();
    await expect(page.getByTestId("trace")).toBeVisible();
    await page.screenshot({ path: "screenshots/ui2/eval-trace-390.png" });
    await ctx.close();
  });
});
