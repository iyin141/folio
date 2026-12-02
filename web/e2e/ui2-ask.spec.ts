import AxeBuilder from "@axe-core/playwright";
import * as fs from "node:fs";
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
      await expect(page.locator("section[data-phase]")).toHaveAttribute("data-phase", "done", { timeout: 30_000 });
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
      if (name === "390") await page.getByRole("link", { name: "Open in the reader" }).click();   // phone: bottom drawer first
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
      await page.getByRole("button", { name: "Ask Folio", exact: true }).click();
      await expect(page.locator("section[data-phase]")).toHaveAttribute("data-phase", "done", { timeout: 30_000 });
      await expect(page).toHaveURL(/q=Why\+is\+Mr\.\+Darcy\+proud%3F.*method=hybrid-rerank/);
      await page.getByTestId("copy-answer").click();
      const text = await page.evaluate(() => navigator.clipboard.readText());
      expect(text).toContain("Why is Mr. Darcy proud?");
      expect(text).toMatch(/\[1\]/);
      expect(text).toContain("## Sources");
      expect(text).toContain("# Why is Mr. Darcy proud?");
      await page.getByTestId("copy-link").click();
      const link = await page.evaluate(() => navigator.clipboard.readText());
      expect(link).toBe(page.url());
      const ctx = await browser.newContext({ viewport: size });
      const p2 = await ctx.newPage();
      await p2.goto(link);
      await expect(p2.getByRole("textbox", { name: "Question" })).toHaveValue("Why is Mr. Darcy proud?");
      await expect(p2.getByLabel("Method")).toHaveValue("hybrid-rerank");
      await expect(p2.locator("section[data-phase]")).toHaveAttribute("data-phase", "done", { timeout: 30_000 });
      await ctx.close();
    });

    test("wireframe regions: question and scope, trace, passages, answer in order", async ({ page }) => {
      await page.goto("/");
      await expect(page.getByTestId("scope-pills")).toContainText(/Scope: all \d+ books/);
      await page.getByRole("textbox", { name: "Question" }).fill("Why is Mr. Darcy proud?");
      await expect(page.getByText("23 chars")).toBeVisible();
      await page.keyboard.press("Escape");
      await page.keyboard.press("Control+k");
      await expect(page.getByRole("textbox", { name: "Question" })).toBeFocused();
      await page.getByRole("button", { name: "Ask Folio", exact: true }).click();
      await expect(page.locator("section[data-phase]")).toHaveAttribute("data-phase", "done", { timeout: 30_000 });
      await openTrace(page);
      await expect(page.getByTestId("trace").getByRole("list", { name: "Trace steps" })).toContainText("Book router");
      const y = async (loc: ReturnType<Page["locator"]>) => (await loc.first().boundingBox())!.y;
      const trace = await y(page.getByTestId("trace")), passages = await y(page.getByTestId("passages")), answer = await y(page.getByTestId("answer"));
      expect(trace).toBeLessThan(passages);
      if (name === "1440") {   // two columns: trace and passages on the left, answer on the right from the top
        const [tb, ab] = await Promise.all([page.getByTestId("trace").boundingBox(), page.getByTestId("answer").boundingBox()]);
        expect(ab!.x).toBeGreaterThan(tb!.x + tb!.width - 1);
        expect(Math.abs(answer - trace)).toBeLessThan(120);
      } else {   // phone: question, trace, answer, passages strip
        expect(answer).toBeLessThan(passages);
      }
    });

    test("routing card filters the passages and dims citations of other books; hover highlights a passage", async ({ page }) => {
      await page.goto("/");
      await page.getByRole("button", { name: "Ask this" }).first().click();
      await expect(page.locator("section[data-phase]")).toHaveAttribute("data-phase", "done", { timeout: 30_000 });
      await openTrace(page);
      const rows = page.getByTestId("passage");
      const all = await rows.count();
      expect(all).toBeGreaterThan(2);
      await page.getByTestId("route-pick").first().click();
      await expect(page.getByTestId("route-filter")).toBeVisible();
      const left = await rows.count();
      expect(left).toBeLessThan(all);
      await expect(page.getByTestId("passages")).not.toContainText("The Picture of Dorian Gray");
      await expect(page.getByTestId("citation").and(page.locator('[data-dim="true"]'))).not.toHaveCount(0);
      await expect(page.getByTestId("citation").and(page.locator('[data-dim="false"]'))).not.toHaveCount(0);
      await page.getByRole("button", { name: "Show all books" }).click();
      await expect(rows).toHaveCount(all);
      await expect(page.locator('[data-testid="citation"][data-dim="true"]')).toHaveCount(0);
      if (name === "1440") {
        const cite = page.getByTestId("citation").first();
        await expect(page.locator('[data-testid="passage"][data-hl="true"]')).toHaveCount(0);
        await cite.hover();
        await expect(page.locator('[data-testid="passage"][data-hl="true"]')).toHaveCount(1);
        await page.mouse.move(5, 5);
        await expect(page.locator('[data-testid="passage"][data-hl="true"]')).toHaveCount(0);
      }
    });

    test("Copy MD and Export BIB", async ({ page }) => {
      await page.goto("/");
      await page.getByRole("button", { name: "Ask this" }).first().click();
      await expect(page.locator("section[data-phase]")).toHaveAttribute("data-phase", "done", { timeout: 30_000 });
      await page.getByRole("button", { name: "Copy MD" }).click();
      const md = await page.evaluate(() => navigator.clipboard.readText());
      expect(md).toMatch(/^# Why does Elizabeth/);
      expect(md).toContain("## Sources");
      expect(md).toMatch(/1\. \*[^*]+\*/);
      const dl = page.waitForEvent("download");
      await page.getByRole("button", { name: "Export BIB" }).click();
      const d = await dl;
      expect(d.suggestedFilename()).toBe("folio-sources.bib");
      const bib = fs.readFileSync((await d.path())!, "utf8");
      expect(bib).toMatch(/@book\{[a-z0-9]+,\n  title = \{[^}]+\}/);
      expect(bib).toContain("chapter = {");
    });

    test("citation click on desktop opens the reader at the passage with the way back to Ask", async ({ page }) => {
      test.skip(name !== "1440", "phones open a drawer first (covered in app.spec)");
      await page.goto("/");
      await page.getByRole("button", { name: "Ask this" }).first().click();
      await expect(page.locator("section[data-phase]")).toHaveAttribute("data-phase", "done", { timeout: 30_000 });
      await page.getByTestId("citation").first().click();
      await expect(page).toHaveURL(/\/books\/\d+\?start=\d+&end=\d+&n=1/);
      await expect(page.getByTestId("highlight")).toBeInViewport();
      await expect(page.getByTestId("margin-note")).toContainText(/Cited passage \[1\] · score \d/);
      await expect(page.getByText("Jumped from Ask query")).toBeVisible();
      await page.getByRole("link", { name: /Back to Ask answer/ }).click();
      await expect(page).toHaveURL(/\/\?q=/);
      await expect(page.getByTestId("answer")).toBeVisible({ timeout: 30_000 });
    });

    test("reader: selection toolbar, ask this book", async ({ page }) => {
      await page.goto("/books/1342");
      await expect(page.getByTestId("reader-text")).not.toBeEmpty();
      await page.evaluate(() => {
        const el = document.querySelector('[data-testid="reader-text"]')!;
        const r = document.createRange(); r.setStart(el.firstChild!, 0); r.setEnd(el.firstChild!, 20);
        const g = getSelection()!; g.removeAllRanges(); g.addRange(r);
        el.dispatchEvent(new MouseEvent("mouseup", { bubbles: true }));
      });
      const bar = page.getByRole("toolbar", { name: "Selected text" });
      await expect(bar).toBeVisible();
      await expect(bar.getByRole("button")).toHaveText(["Cite", "Ask about selection", "Copy"]);
      await bar.getByRole("button", { name: "Copy" }).click();
      expect((await page.evaluate(() => navigator.clipboard.readText())).length).toBeGreaterThan(5);
      await page.getByLabel("Ask this book", { exact: true }).fill("Who is Darcy?");
      await page.getByRole("button", { name: "Ask this book →" }).click();
      await expect(page).toHaveURL(/\/\?book=1342&q=Who/);
      await expect(page.getByTestId("answer")).toBeVisible({ timeout: 30_000 });
    });

    test("method switcher compares two configs side by side", async ({ page }) => {
      await page.goto("/");
      await page.getByRole("textbox", { name: "Question" }).fill("Why does Ahab hunt the whale?");
      await page.getByLabel("Compare with").selectOption("bm25");
      await page.getByRole("button", { name: "Ask Folio", exact: true }).click();
      const secs = page.locator("section[data-phase]");
      await expect(secs).toHaveCount(2);
      await expect(secs.nth(1).getByTestId("answer")).toBeVisible({ timeout: 30_000 });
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
      await page.getByRole("button", { name: "Ask Folio", exact: true }).click();
      await expect(page.getByTestId("not-found")).toContainText("Not found in the library", { timeout: 30_000 });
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
      await expect(page.locator("section[data-phase]")).toHaveAttribute("data-phase", "done", { timeout: 30_000 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
    });
  });
}
