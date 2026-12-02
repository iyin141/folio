import { test } from "@playwright/test";

// Review screenshots: every page, dark and light, at 1280 and 375. Run with SHOTS=1 (skipped otherwise).
test.skip(!process.env.SHOTS, "set SHOTS=1 to capture review screenshots");

const PAGES: [string, string][] = [["/", "ask"], ["/books", "books"], ["/uploads", "uploads"], ["/books/1342?start=2000&end=2400", "reader"], ["/galaxy", "galaxy"], ["/eval", "eval"], ["/about", "about"]];

for (const [w, h] of [[1280, 900], [375, 800]]) {
  for (const theme of ["dark", "light"]) {
    test(`screens ${theme} ${w}`, async ({ browser }) => {
      test.setTimeout(120_000);
      const ctx = await browser.newContext({ viewport: { width: w, height: h } });
      await ctx.addInitScript((t) => { try { localStorage.setItem("folio-theme", t); } catch {} }, theme);
      const page = await ctx.newPage();
      for (const [path, name] of PAGES) {
        await page.goto(path);
        await page.waitForLoadState("networkidle");
        await page.waitForTimeout(name === "galaxy" ? 1200 : 400);
        await page.screenshot({ path: `screenshots/${name}-${theme}-${w}.png`, fullPage: name !== "galaxy" });
      }
      // a finished ask run, then its citation sheet
      await page.goto("/");
      await page.getByRole("button", { name: "Use an example" }).click();
      await page.getByRole("button", { name: "Ask Folio", exact: true }).click();
      await page.waitForSelector('section[data-phase="composing"]');
      await page.waitForTimeout(500);
      await page.screenshot({ path: `screenshots/ask-running-${theme}-${w}.png`, fullPage: true });
      await page.waitForSelector('section[data-phase="done"]', { timeout: 20_000 });
      await page.screenshot({ path: `screenshots/ask-done-${theme}-${w}.png`, fullPage: true });
      await page.getByTestId("citation").first().click();
      await page.waitForTimeout(300);
      await page.screenshot({ path: `screenshots/ask-sheet-${theme}-${w}.png` });
      await ctx.close();
    });
  }
}
