// Rasterize only the package's own escaped, local table HTML. No external resources.
import fs from "node:fs/promises";
import path from "node:path";
import { pathToFileURL } from "node:url";

const [output, frontend] = process.argv.slice(2);
if (!output || !frontend) throw new Error("Usage: node render_tables.mjs OUTPUT FRONTEND");
const { chromium } = await import(pathToFileURL(path.join(frontend, "node_modules/playwright/index.mjs")).href);
const browser = await chromium.launch({ headless: true });
try {
  const page = await browser.newPage({ viewport: { width: 1100, height: 900 }, deviceScaleFactor: 2 });
  await page.route("**/*", async (route) => {
    if (route.request().url().startsWith("file:")) return route.continue();
    return route.abort();
  });
  const tables = (await fs.readdir(path.join(output, "tables"))).filter((name) => /^table-\d{3}\.html$/.test(name)).sort();
  for (const name of tables) {
    await page.goto(pathToFileURL(path.join(output, "tables", name)).href);
    await page.evaluate(() => document.fonts.ready);
    const table = page.locator("table");
    await table.screenshot({ path: path.join(output, "assets", name.replace(/\.html$/, ".png")), animations: "disabled" });
  }
  console.log(`Rendered ${tables.length} local tables`);
} finally {
  await browser.close();
}
