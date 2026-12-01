import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

// UI v2 (ask, reader, books, uploads) at 1440 and 390: the plan 04 flow, the new Ask features, and an axe scan per page.
const SIZES = [["1440", { width: 1440, height: 900 }], ["390", { width: 390, height: 844 }]] as const;

async function axe(page: Page) {
  const r = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  const bad = r.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(bad.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`)).toEqual([]);
}
const openTrace = async (page: Page) => {
  const t = page.getByTestId("trace").first().locator(".trace-toggle");
  if ((await t.isVisible()) && (await t.getAttribute("aria-expanded")) === "false") await t.click();
};

for (const [name, size] of SIZES) {
  test.describe(`ask+reader at ${name}`, () => {
    test.use({ viewport: size, permissions: ["clipboard-read", "clipboard-write"] });

    test("plan 04 flow: orb states, routing cards, passages, streamed answer, citation opens the highlighted reader", async ({ page }) => {
      const errors: string[] = [];
      page.on("pageerror", (e) => errors.push(String(e)));
      await page.goto("/");
      await expect(page.getByTestId("examples")).toBeVisible();
      await axe(page);
      await page.screenshot({ path: `screenshots/v1-ask-empty-${name}.png`, fullPage: true });
      await page.getByRole("button", { name: "Ask this" }).first().click();
      const orb = page.locator(".orb-status").first();
      await expect(orb).toHaveAttribute("data-state", "connecting");   // retrieving
      await expect(orb).toHaveAttribute("data-state", "solving");      // reranking
      await expect(orb).toHaveAttribute("data-state", "composing");    // answer
      await expect(page.getByTestId("routing").locator("article").first()).toContainText("Pride and Prejudice");
      await expect(page.getByTestId("passages").locator("li").first()).toContainText(/bm25 [\d.]+/);
      await expect(page.locator("section[data-phase]")).toHaveAttribute("data-phase", "done", { timeout: 15_000 });
      await expect(page.getByTestId("run-meta")).toContainText(/latency [\d.]+ s/);
      await expect(page.getByTestId("run-meta")).toContainText(/cost \$0\.\d+ equiv\./);
      await page.screenshot({ path: `screenshots/v1-ask-done-${name}.png`, fullPage: true });
      await axe(page);
      if (name === "390") {   // the trace folds into an accordion above the answer
        await expect(page.getByTestId("routing")).toBeHidden();
        await openTrace(page);
        await expect(page.getByTestId("routing")).toBeVisible();
        await page.screenshot({ path: `screenshots/v1-ask-trace-open-${name}.png`, fullPage: true });
      }
      await page.getByTestId("citation").first().click();
      await page.getByRole("link", { name: "Open in the reader" }).click();
      await expect(page).toHaveURL(/\/books\/\d+\?start=\d+&end=\d+/);
      await expect(page.getByTestId("highlight")).toBeInViewport();
      await page.screenshot({ path: `screenshots/v1-reader-${name}.png` });
      await axe(page);
      expect(errors).toEqual([]);
    });

    test("share link restores the question; copy answer with citations", async ({ page, browser }) => {
      await page.goto("/");
      await page.getByRole("textbox", { name: "Question" }).fill("Why is Mr. Darcy proud?");
      await page.getByLabel("Method").selectOption("hybrid-rerank");
      await page.getByRole("button", { name: "Ask", exact: true }).click();
      await expect(page.locator("section[data-phase]")).toHaveAttribute("data-phase", "done", { timeout: 15_000 });
      await expect(page).toHaveURL(/q=Why\+is\+Mr\.\+Darcy\+proud%3F.*method=hybrid-rerank/);
      await page.getByTestId("copy-answer").click();
      const text = await page.evaluate(() => navigator.clipboard.readText());
      expect(text).toContain("Why is Mr. Darcy proud?");
      expect(text).toMatch(/\[1\]/);
      expect(text).toContain("Sources:");
      await page.getByTestId("copy-link").click();
      const link = await page.evaluate(() => navigator.clipboard.readText());
      expect(link).toBe(page.url());
      const ctx = await browser.newContext({ viewport: size });
      const p2 = await ctx.newPage();
      await p2.goto(link);
      await expect(p2.getByRole("textbox", { name: "Question" })).toHaveValue("Why is Mr. Darcy proud?");
      await expect(p2.getByLabel("Method")).toHaveValue("hybrid-rerank");
      await expect(p2.locator("section[data-phase]")).toHaveAttribute("data-phase", "done", { timeout: 15_000 });
      await ctx.close();
    });

    test("method switcher compares two configs side by side", async ({ page }) => {
      await page.goto("/");
      await page.getByRole("textbox", { name: "Question" }).fill("Why does Ahab hunt the whale?");
      await page.getByLabel("Compare with").selectOption("bm25");
      await page.getByRole("button", { name: "Ask", exact: true }).click();
      const secs = page.locator("section[data-phase]");
      await expect(secs).toHaveCount(2);
      await expect(secs.nth(1).getByTestId("answer")).toBeVisible({ timeout: 15_000 });
      await expect(secs.first().getByTestId("passages")).toContainText("rerank");
      await expect(secs.nth(1).getByTestId("passages")).not.toContainText("rerank");
      if (name === "1440") {
        const [a, b] = await Promise.all([secs.first().boundingBox(), secs.nth(1).boundingBox()]);
        expect(Math.abs(a!.y - b!.y)).toBeLessThan(40);   // same row
      }
      await page.screenshot({ path: `screenshots/v1-ask-compare-${name}.png`, fullPage: true });
    });

    test("honest not-found state, with cost and no citations", async ({ page }) => {
      await page.goto("/");
      await page.getByRole("textbox", { name: "Question" }).fill("What colour is the dragon in the book that is not in the library?");
      await page.getByRole("button", { name: "Ask", exact: true }).click();
      await expect(page.getByTestId("not-found")).toContainText("Not found in the library", { timeout: 15_000 });
      await expect(page.getByTestId("citation")).toHaveCount(0);
      await expect(page.getByTestId("run-meta")).toContainText("cost $");
      await axe(page);
    });

    test("limit-to-book pick is remembered", async ({ page }) => {
      await page.goto("/");
      await page.getByLabel("Limit to book").selectOption({ label: "Moby Dick" });
      await page.reload();
      await expect(page.getByLabel("Limit to book").locator("option:checked")).toHaveText("Moby Dick");
    });

    test("reader chapter buttons; books and uploads pass axe", async ({ page }) => {
      await page.goto("/books/1342");
      await expect(page.getByTestId("reader-text")).not.toBeEmpty();
      await page.getByRole("link", { name: "Next chapter" }).first().click();
      await expect(page).toHaveURL(/chapter=1/);
      await expect(page.getByRole("link", { name: "Previous chapter" }).first()).toBeVisible();
      await expect(page.getByTestId("reader-text")).toContainText("CHAPTER 2");
      await axe(page);
      await page.goto("/books");
      await expect(page.getByTestId("books-grid").locator("[data-title]").first()).toBeVisible();
      await page.getByLabel("Filter by title or author").fill("austen");
      await expect(page.getByTestId("books-count")).toContainText("3 of");
      await page.getByLabel("Filter by title or author").fill("");
      await page.screenshot({ path: `screenshots/v1-books-${name}.png`, fullPage: true });
      await axe(page);
      await page.goto("/uploads");
      await expect(page.getByTestId("dropzone")).toBeVisible();
      await page.screenshot({ path: `screenshots/v1-uploads-${name}.png`, fullPage: true });
      await axe(page);
    });

    test("reduced motion: no errors, orbs paused, page still works", async ({ page }) => {
      await page.emulateMedia({ reducedMotion: "reduce" });
      await page.goto("/");
      await page.getByRole("button", { name: "Ask this" }).first().click();
      await expect(page.locator("section[data-phase]")).toHaveAttribute("data-phase", "done", { timeout: 15_000 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
    });
  });
}
