import { pointFor } from "./knowledge-support";
import { randomBytes, randomUUID } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";
import type { ImportJobCreated } from "../src/live/question-imports/types";

const teacher = { login: process.env.QINGJUAN_E2E_TEACHER_A_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_A_PASSWORD };
const teacherB = { login: process.env.QINGJUAN_E2E_TEACHER_B_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_B_PASSWORD };
test.skip(process.env.QINGJUAN_E2E_DISPOSABLE !== "1" || !process.env.QINGJUAN_BACKEND_URL || ![teacher, teacherB].every((user) => user.login && user.password), "ZIP导入回归仅使用运行器提供的独立临时数据库和虚构账号");
test.setTimeout(120_000);
const importPath = "/api/v1/teacher/question-import-jobs";
const isImport = (url: URL) => url.pathname === importPath;
async function login(page: Page, credentials = teacher) {
  await page.goto("/live/login");
  await page.getByLabel("账号", { exact: true }).fill(credentials.login!);
  await page.getByLabel("密码", { exact: true }).fill(credentials.password!);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page.getByTestId("live-identity")).toBeVisible();
}

// A small standard ZIP writer: fixture bytes stay inside the disposable test.
// Entries use stored compression and UTF-8 paths, with real CRCs and a central directory.
function crc32(data: Buffer) {
  let crc = 0xffffffff;
  for (const byte of data) { crc ^= byte; for (let bit = 0; bit < 8; bit++) crc = crc & 1 ? 0xedb88320 ^ (crc >>> 1) : crc >>> 1; }
  return (crc ^ 0xffffffff) >>> 0;
}
function zip(entries: [string, Buffer][]) {
  const bodies: Buffer[] = [], directory: Buffer[] = []; let offset = 0;
  for (const [path, bytes] of entries) {
    const name = Buffer.from(path, "utf8"), checksum = crc32(bytes), local = Buffer.alloc(30), central = Buffer.alloc(46);
    local.writeUInt32LE(0x04034b50, 0); local.writeUInt16LE(20, 4); local.writeUInt16LE(0x800, 6); local.writeUInt32LE(checksum, 14); local.writeUInt32LE(bytes.length, 18); local.writeUInt32LE(bytes.length, 22); local.writeUInt16LE(name.length, 26);
    central.writeUInt32LE(0x02014b50, 0); central.writeUInt16LE(20, 4); central.writeUInt16LE(20, 6); central.writeUInt16LE(0x800, 8); central.writeUInt32LE(checksum, 16); central.writeUInt32LE(bytes.length, 20); central.writeUInt32LE(bytes.length, 24); central.writeUInt16LE(name.length, 28); central.writeUInt32LE(offset, 42);
    bodies.push(local, name, bytes); directory.push(central, name); offset += local.length + name.length + bytes.length;
  }
  const central = Buffer.concat(directory), end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0); end.writeUInt16LE(entries.length, 8); end.writeUInt16LE(entries.length, 10); end.writeUInt32LE(central.length, 12); end.writeUInt32LE(offset, 16);
  return Buffer.concat([...bodies, central, end]);
}
async function fixture(page: Page, invalid = false) {
  const suffix = randomBytes(5).toString("hex"), tag = `ZIP回归-${suffix}`, packageId = randomUUID();
  const data = await page.evaluate(() => { const canvas = document.createElement("canvas"); canvas.width = 5; canvas.height = 5; const ctx = canvas.getContext("2d")!; ctx.fillStyle = "#0f766e"; ctx.fillRect(0, 0, 5, 5); return canvas.toDataURL("image/png").split(",")[1]!; });
  await pointFor(page, "科学", tag);
  const content = { subject: "科学", options: [], blankCount: 0, rubric: "" };
  const questions = [
    { importKey: "image-judge", sourceNumber: "01", request: { defaultScore: 2, content: { ...content, questionType: "judge", stem: [{ type: "text", text: `导入图文-${suffix}` }, { type: "image", assetPath: "assets/sample.png", alt: "回归配图" }], referenceAnswer: invalid ? "invalid-answer" : "true" } } },
    { importKey: "text-essay", sourceNumber: "02", request: { defaultScore: 3, content: { ...content, questionType: "essay", stem: [{ type: "text", text: `导入简答-${suffix}` }], referenceAnswer: "描述证据。" } } },
  ];
  return { suffix, packageId, file: { name: `questions-${suffix}.zip`, mimeType: "application/zip", buffer: zip([["questions.json", Buffer.from(JSON.stringify({ version: 3, packageId, questions }))], ["assets/sample.png", Buffer.from(data, "base64")]]) } };
}
async function open(page: Page) {
  await page.getByRole("button", { name: "批量导入", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "批量导入题目", exact: true }); await expect(dialog).toBeVisible(); return dialog;
}
async function choose(page: Page, data: Awaited<ReturnType<typeof fixture>>) {
  const dialog = await open(page);
  for (const [label, option] of [["导入学科", "科学"], ["导入年级", "5年级"], ["导入册书", "五年级上册 · E2E 验收版"]]) {
    const select = dialog.getByRole("combobox", { name: label!, exact: true });
    await select.focus();
    await select.press("ArrowDown");
    await page.getByRole("option", { name: option!, exact: true }).click();
  }
  await dialog.getByTestId("question-import-upload").locator("input[type=file]").setInputFiles(data.file);
  await expect(dialog.getByText(data.file.name, { exact: true })).toBeVisible(); return dialog;
}
async function submit(page: Page, name = "确认导入") {
  const response = page.waitForResponse((r) => r.request().method() === "POST" && isImport(new URL(r.url())));
  await page.getByRole("dialog", { name: "批量导入题目", exact: true }).getByRole("button", { name, exact: true }).click();
  return await response;
}

test("版本3图文导入丢失回执后核对原批次，刷新仍能读取配图", async ({ page }) => {
  await login(page);
  const data = await fixture(page);
  await page.goto("/live/teacher/questions");
  const dialog = await choose(page, data);
  let requests = 0;
  let created: ImportJobCreated | undefined;
  await page.route(isImport, async (route) => {
    requests++;
    if (requests === 1) {
      const response = await route.fetch();
      expect(response.status(), await response.text()).toBe(202);
      created = await response.json() as ImportJobCreated;
      await route.fulfill({ status: 202, json: { job: {} } });
      return;
    }
    await route.continue();
  });
  await submit(page);
  await expect(dialog.getByText(/导入结果尚未确认，原ZIP已保留/)).toBeVisible();
  await expect(dialog.getByText(data.file.name, { exact: true })).toBeVisible();
  expect(requests).toBe(1);
  expect(created?.job.packageId).toBe(data.packageId);
  expect(created?.createdQuestionCount).toBe(2);
  expect(created?.createdMediaCount).toBe(1);

  const response = await submit(page, "重试原导入包");
  expect(response.status()).toBe(200);
  const replay = await response.json() as ImportJobCreated;
  expect(replay.replayed).toBe(true);
  expect(replay.createdQuestionCount).toBe(0);
  expect(replay.job.id).toBe(created?.job.id);
  expect(replay.job.items.map((item) => item.questionId)).toEqual(created?.job.items.map((item) => item.questionId));
  expect(requests).toBe(2);

  await expect(page).toHaveURL(new RegExp("/live/teacher/questions/imports/" + replay.job.id + "$"));
  await page.reload();
  const card = page.locator('article[data-import-key="image-judge"]');
  await expect(card.getByText('导入图文-' + data.suffix, { exact: true })).toBeVisible();
  await expect.poll(() => card.locator("img").evaluateAll((images) => images.some((image) => (image as HTMLImageElement).naturalWidth > 0))).toBe(true);
});

test("题目错误整包拒绝，聚焦保留文件，跨标签换人清除旧包", async ({ page, context }) => {
  await login(page); const data = await fixture(page, true); await page.goto("/live/teacher/questions"); const dialog = await choose(page, data);
  const response = await submit(page); expect(response.status()).toBe(422); await expect(dialog.getByText("image-judge", { exact: true })).toBeVisible();
  await expect(dialog.getByText(data.file.name, { exact: true })).toBeVisible(); const list = await page.request.get(`/api/v1/teacher/questions?status=draft&keyword=${data.suffix}`); expect((await list.json()).total).toBe(0);
  const check = page.waitForResponse((r) => new URL(r.url()).pathname === "/api/v1/me"); await page.evaluate(() => window.dispatchEvent(new Event("focus"))); await check;
  await expect(dialog.getByText(data.file.name, { exact: true })).toBeVisible();
  const other = await context.newPage(); await other.goto("/live/account"); await other.getByRole("button", { name: "退出登录", exact: true }).click(); await expect(other).toHaveURL(/\/live\/login/); await login(other, teacherB);
  await page.bringToFront(); const me = page.waitForResponse((r) => new URL(r.url()).pathname === "/api/v1/me"); await page.evaluate(() => window.dispatchEvent(new Event("focus"))); await me;
  await expect(page.getByRole("dialog", { name: "批量导入题目", exact: true })).toHaveCount(0); await expect(page.getByText(data.file.name, { exact: true })).toHaveCount(0);
  // Logout correctly left the old workspace. Enter the new teacher's question list explicitly.
  await page.goto("/live/teacher/questions");
  const clean = await open(page); await expect(clean.getByTestId("question-import-upload").locator("button")).toHaveText("选择ZIP导入包"); await expect(clean.getByText("image-judge", { exact: true })).toHaveCount(0);
});
