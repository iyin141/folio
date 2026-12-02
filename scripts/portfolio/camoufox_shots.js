// Run inside the firecrawl camoufox-service container (cwd /usr/src/app):
//   node /tmp/camoufox_shots.js /tmp/jobs.json /tmp/shots
// jobs.json = [{ "name": "folio-ask-desktop", "url": "http://host.docker.internal:8180/", "width": 1440, "waitFor": "css selector or null", "waitMs": 3000 }]
// Drives Camoufox directly (the service's HTTP guard refuses private addresses; these are our own local apps).
const { Camoufox } = require("/usr/src/app/node_modules/camoufox-js");
const fs = require("fs");
const path = require("path");

(async () => {
  const [jobsFile, outDir] = process.argv.slice(2);
  const jobs = JSON.parse(fs.readFileSync(jobsFile, "utf8"));
  fs.mkdirSync(outDir, { recursive: true });
  // Camoufox's juggler rejects Playwright's viewport calls (isMobile), so the size is the launch window: one browser per width.
  const browsers = {};
  const browserFor = async (w) => {
    const h = w <= 500 ? 844 : 900;
    // no `screen` limits: the fingerprint generator has no desktop profile with a phone-sized screen; the window sets the size
    // Firefox will not open a window narrower than 500 px: for phone widths, open 500 px and scale CSS pixels so innerWidth == w
    // (the window is given in CSS px; with devPixelsPerPx = 500/w a w-wide CSS window is 500 device px, Firefox's minimum)
    browsers[w] = browsers[w] || await Camoufox({ headless: true, i_know_what_im_doing: true, window: [Math.max(w, 500), h] });
    return browsers[w];
  };
  for (const j of jobs) {
    const browser = await browserFor(j.width);
    const ctx = await browser.newContext({ viewport: null, reducedMotion: "reduce", colorScheme: "dark" });
    const page = await ctx.newPage();
    console.log("  innerWidth", await page.evaluate(() => window.innerWidth).catch(() => "?"));
    let ok = false;
    if (j.width < 500) {                                                   // phone width: the app in a j.width-wide iframe (its own viewport)
      for (let attempt = 0; attempt < 2 && !ok; attempt++) {
        try {
          await page.setContent(`<body style="margin:0;background:#15161A"><iframe id="f" src="${j.url}" style="display:block;width:${j.width}px;height:844px;border:0"></iframe></body>`);
          const fh = await page.waitForSelector("#f");
          const frame = await fh.contentFrame();
          await frame.waitForLoadState("networkidle", { timeout: 90000 });
          if (j.waitFor) await frame.waitForSelector(j.waitFor, { timeout: 240000 });
          await page.waitForTimeout(j.waitMs || 2500);
          console.log("  frame innerWidth", await frame.evaluate(() => window.innerWidth));
          if ((await frame.innerText("body")).trim().length < 40) throw new Error("blank page");
          const fullH = await frame.evaluate(() => Math.max(document.documentElement.scrollHeight, document.body.scrollHeight));
          await page.evaluate((hh) => { document.getElementById("f").style.height = hh + "px"; }, fullH);
          await page.waitForTimeout(800);
          await fh.screenshot({ path: path.join(outDir, j.name + ".png") });
          ok = true;
          console.log("ok", j.name);
        } catch (e) {
          console.log("retry", j.name, String(e.message || e).slice(0, 160));
        }
      }
    }
    for (let attempt = 0; attempt < 2 && !ok && j.width >= 500; attempt++) {   // retry once if blank
      try {
        await page.goto(j.url, { waitUntil: "networkidle", timeout: 90000 });
        if (j.waitFor) await page.waitForSelector(j.waitFor, { timeout: 240000 });
        await page.waitForTimeout(j.waitMs || 2500);
        const text = (await page.innerText("body")).trim();
        if (text.length < 40) throw new Error("blank page");
        await page.screenshot({ path: path.join(outDir, j.name + ".png"), fullPage: true });
        ok = true;
        console.log("ok", j.name);
      } catch (e) {
        console.log("retry", j.name, String(e.message || e).slice(0, 160));
      }
    }
    if (!ok) console.log("FAILED", j.name);
    await ctx.close();
  }
  for (const b of Object.values(browsers)) await b.close();
})();
