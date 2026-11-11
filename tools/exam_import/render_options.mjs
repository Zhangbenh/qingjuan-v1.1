// Render the four preserved vector option groups into PNG for the existing image API.
import fs from "node:fs/promises";
import path from "node:path";
import { pathToFileURL } from "node:url";

const [output, frontend] = process.argv.slice(2);
if (!output || !frontend) throw new Error("Usage: node render_options.mjs OUTPUT FRONTEND");
const { chromium } = await import(pathToFileURL(path.join(frontend, "node_modules/playwright/index.mjs")).href);
const browser = await chromium.launch({ headless: true });
try {
  const page = await browser.newPage({ viewport: { width: 400, height: 340 }, deviceScaleFactor: 2 });
  await page.route("**/*", async (route) => {
    if (route.request().url().startsWith("file:")) return route.continue();
    return route.abort();
  });
  const drawings = (await fs.readdir(path.join(output, "option-drawings"))).filter((name) => /^q1-[A-D]\.svg$/.test(name)).sort();
  if (drawings.length !== 4) throw new Error("Expected four source option drawings");
  for (const name of drawings) {
    await page.goto(pathToFileURL(path.join(output, "option-drawings", name)).href);
    await page.locator("svg").screenshot({ path: path.join(output, "assets", `option-${name.replace(/\.svg$/, ".png")}`), animations: "disabled" });
  }
  console.log("Rendered 4 preserved vector option images");
} finally {
  await browser.close();
}
