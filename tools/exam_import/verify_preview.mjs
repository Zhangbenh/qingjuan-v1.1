// Check the offline preview in a separate Chromium, leaving existing tabs alone.
import fs from "node:fs/promises";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const target = process.argv[2] || "http://127.0.0.1:8766/preview.html";
const output = path.resolve(process.argv[3] || path.join(root, "artifacts/exam-import-review"));
const { chromium } = await import(pathToFileURL(path.join(root, "frontend/node_modules/playwright/index.mjs")).href);
const origin = new URL(target).origin;
if (!["127.0.0.1", "localhost"].includes(new URL(target).hostname)) throw new Error("Only a local preview is allowed");
await fs.mkdir(output, { recursive: true });
const browser = await chromium.launch({ headless: true });
const externalRequests = [], failedRequests = [], errors = [];
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 });
  await page.route("**/*", async (route) => {
    const request = route.request();
    if (new URL(request.url()).origin !== origin || request.method() !== "GET") {
      externalRequests.push(`${request.method()} ${request.url()}`);
      return route.abort();
    }
    return route.continue();
  });
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("response", (response) => { if (response.status() >= 400) failedRequests.push(response.url()); });
  const response = await page.goto(target, { waitUntil: "networkidle" });
  if (response.status() !== 200) throw new Error("Preview did not return 200");
  await page.evaluate(() => document.fonts.ready);
  await page.locator("img").evaluateAll((images) => Promise.all(images.map((image) => image.decode())));
  const count = await page.locator("article.question").count();
  if (count !== 50) throw new Error(`Expected 50 questions, got ${count}`);
  const options = await page.locator("article.question").evaluateAll((cards) => cards.map((card) => card.querySelectorAll("li[data-option]").length));
  if (options.some((number) => number !== 4)) throw new Error("Question options are incomplete");
  const visualContent = await page.locator("article.question").evaluateAll((cards) => cards.map((card) => ({
    texts: [...card.querySelectorAll("p.text, figcaption")].map((element) => element.textContent.trim()),
  })));
  if (visualContent.some((card) => card.texts.some((text) => /^题\s*\d+(?:\s*[—–\-至]\s*\d+)?\s*图/.test(text)))) throw new Error("Printed figure numbers remain visible");
  for (const id of ["q001", "q005"]) {
    const card = page.locator(`#${id}`);
    if (await card.locator(".options img").count() !== 4 || await card.locator("img").count() !== 4) throw new Error("Option images must be inside the four options");
    const geometry = await card.locator(".options li").evaluateAll((items) => items.map((item) => {
      const parent = item.getBoundingClientRect(), child = item.querySelector("img").getBoundingClientRect();
      return child.left >= parent.left - 1 && child.right <= parent.right + 1 && child.top >= parent.top - 1 && child.bottom <= parent.bottom + 1;
    }));
    if (geometry.some((valid) => !valid)) throw new Error("A picture overflows its option");
  }
  const references = page.locator(".reference");
  if (await references.count() !== 50 || !await references.first().isVisible()) throw new Error("Reference answers are missing");
  await page.locator("#answers").uncheck();
  if (await references.first().isVisible()) throw new Error("Hide references control failed");
  await page.locator("#answers").check();
  if (!await references.last().isVisible()) throw new Error("Show references control failed");
  for (const [width, height] of [[1280, 720], [1440, 900], [1920, 1080]]) {
    await page.setViewportSize({ width, height });
    const valid = await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth);
    if (!valid) throw new Error(`Preview overflows at ${width}`);
    await page.screenshot({ path: path.join(output, `preview-${width}.png`), animations: "disabled" });
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  for (let number = 1; number <= 50; number++) {
    const id = `q${String(number).padStart(3, "0")}`;
    const card = page.locator(`#${id}`);
    await card.screenshot({ path: path.join(output, `${id}.png`), animations: "disabled" });
  }
  if (externalRequests.length || failedRequests.length || errors.length) throw new Error(JSON.stringify({ externalRequests, failedRequests, errors }));
  const report = { status: "passed", questions: count, imageElements: await page.locator("img").count(), optionsPerQuestion: 4, referenceToggle: "passed", optionPicturesGrouped: "passed", printedFigureNumbersRemoved: "passed", desktopViewports: ["1280x720", "1440x900", "1920x1080"], externalRequests: 0, writeRequests: 0, failedResources: 0, pageErrors: 0, questionScreenshots: 50 };
  await fs.writeFile(path.join(output, "browser-verification.json"), JSON.stringify(report, null, 2) + "\n");
  console.log(JSON.stringify(report));
} finally {
  await browser.close();
}
