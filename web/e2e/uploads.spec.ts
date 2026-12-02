import { expect, test, type Page } from "@playwright/test";

const txt = (name: string, size = 2000) => ({ name, mimeType: "text/plain", buffer: Buffer.alloc(size, "a") });
const row = (page: Page, text: string) => page.getByTestId("uploads-table").locator("tr", { hasText: text });
async function clear(page: Page) {
  await page.goto("/uploads");
  await expect(page.getByTestId("empty").or(page.getByTestId("uploads-table"))).toBeVisible();
  for (let n = await page.getByRole("button", { name: "Delete", exact: true }).count(); n > 0; n--) {
    await page.getByRole("button", { name: "Delete", exact: true }).first().click();
    await page.getByRole("button", { name: "Yes, delete" }).click();
    await expect(page.getByRole("button", { name: "Delete", exact: true })).toHaveCount(n - 1);
  }
}

test.beforeEach(async ({ page }) => { await clear(page); });

test("upload a file and a link: statuses reach Ready, open, ask, delete", async ({ page }) => {
  test.setTimeout(60_000);
  await expect(page.getByTestId("empty")).toBeVisible();
  await expect(page.getByText("They are deleted after 7 days.")).toBeVisible();
  await expect(page.getByTestId("limits")).toContainText("0 of 10 uploads");

  await page.locator("#file").setInputFiles(txt("My Notes.txt"));
  await expect(row(page, "My Notes.txt")).toBeVisible();
  await page.locator("#url").fill("https://example.org/essay");
  await page.getByRole("button", { name: "Add link" }).click();
  await expect(row(page, "https://example.org/essay")).toBeVisible();
  await expect(page.locator("tr[data-status]:not([data-status=ready]):not([data-status=failed])").first()).toBeVisible();   // in progress
  await page.screenshot({ path: "screenshots/uploads-progress.png", fullPage: true });

  await expect(page.locator("tr[data-status=ready]")).toHaveCount(2, { timeout: 30_000 });
  await expect(row(page, "My Notes.txt")).toContainText("Ready");
  await expect(row(page, "My Notes.txt")).toContainText("in 7 days");
  await expect(page.getByTestId("limits")).toContainText("2 of 10 uploads");
  await page.screenshot({ path: "screenshots/uploads-ready.png", fullPage: true });

  // it is on the Books page as "yours"
  await page.goto("/books");
  await expect(page.getByTestId("books-grid").locator("[data-title]", { hasText: "My Notes" })).toContainText("yours");

  // Open reads it; Ask pre-selects it
  await page.goto("/uploads");
  await row(page, "My Notes.txt").getByRole("link", { name: "Open" }).click();
  await expect(page).toHaveURL(/\/books\/100000000\d/);
  await expect(page.getByRole("heading", { name: "My Notes" })).toBeVisible();
  await page.goto("/uploads");
  await row(page, "My Notes.txt").getByRole("link", { name: "Ask" }).click();
  await expect(page.getByLabel("Limit to book")).toHaveValue(/100000000\d/);
  await page.getByRole("radio", { name: "My uploads" }).check();
  await page.getByRole("textbox", { name: "Question" }).fill("What is this about?");
  await page.getByRole("button", { name: "Ask Folio", exact: true }).click();
  await expect(page.locator("section[data-phase]")).toHaveAttribute("data-phase", "done", { timeout: 20_000 });
  await expect(page.getByTestId("routing")).toContainText("yours");

  // delete asks first
  await page.goto("/uploads");
  await row(page, "My Notes.txt").getByRole("button", { name: "Delete" }).click();
  await row(page, "My Notes.txt").getByRole("button", { name: "Keep it" }).click();
  await expect(row(page, "My Notes.txt")).toBeVisible();
  await row(page, "My Notes.txt").getByRole("button", { name: "Delete" }).click();
  await row(page, "My Notes.txt").getByRole("button", { name: "Yes, delete" }).click();
  await expect(row(page, "My Notes.txt")).toHaveCount(0);
  await expect(page.getByTestId("limits")).toContainText("1 of 10 uploads");
});

test("a failed upload shows its sentence", async ({ page }) => {
  await page.locator("#file").setInputFiles(txt("bad.txt"));
  await expect(row(page, "bad.txt")).toContainText("Not enough text to index", { timeout: 15_000 });
});

test("a file over the limit is refused before sending", async ({ page }) => {
  let posted = false;
  page.on("request", (r) => { if (r.method() === "POST" && r.url().includes("/uploads")) posted = true; });
  await page.locator("#file").setInputFiles(txt("huge.txt", 6 * 1048576));
  await expect(page.locator(".err")).toContainText("the limit is 5.0 MB");
  expect(posted).toBe(false);
  await expect(page.getByTestId("empty")).toBeVisible();
});

test("a server refusal shows the API's sentence", async ({ page }) => {
  await page.locator("#file").setInputFiles({ name: "pic.png", mimeType: "image/png", buffer: Buffer.alloc(100) });
  await expect(page.locator(".err")).toContainText("That file type is not supported");
});

test("links off: the field is replaced by a note", async ({ page, context }) => {
  await context.addCookies([{ name: "mock-links-off", value: "1", url: `http://localhost:${process.env.PW_PORT ?? 3040}` }]);
  await page.goto("/uploads");
  await expect(page.getByTestId("links-off")).toBeVisible();
  await expect(page.getByRole("button", { name: "Add link" })).toHaveCount(0);
  await context.clearCookies();
});

test("rate-limited ask keeps the passages and shows the notice", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("textbox", { name: "Question" }).fill("What is the limit of Darcy's pride?");
  await page.getByRole("button", { name: "Ask Folio", exact: true }).click();
  await expect(page.getByTestId("rate-limited")).toHaveText("Daily answer limit reached for this browser. Search results are shown; answers resume tomorrow.");
  await expect(page.getByTestId("passages").locator("li").first()).toBeVisible();
  await expect(page.getByTestId("answer")).toHaveCount(0);
  await expect(page.locator(".err")).toHaveCount(0);
});

test("/uploads has no horizontal scroll at 375px", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 800 });
  await page.locator("#file").setInputFiles(txt("a-rather-long-file-name-for-a-narrow-phone-screen.txt"));
  await expect(page.getByTestId("uploads-table")).toBeVisible();
  const w = await page.evaluate(() => ({ s: document.documentElement.scrollWidth, c: document.documentElement.clientWidth }));
  expect(w.s).toBeLessThanOrEqual(w.c);
  await page.screenshot({ path: "screenshots/uploads-375.png", fullPage: true });
});
