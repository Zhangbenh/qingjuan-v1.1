import { requestSessionCheck } from "./session-sync";
import { randomUUID } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";
import { pointFor, setKnowledgeNode } from "./knowledge-support";
import type { KnowledgeNode } from "../src/live/knowledge/types";
import type { ImportJobCreated } from "../src/live/question-imports/types";

const teacher = { login: process.env.QINGJUAN_E2E_TEACHER_A_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_A_PASSWORD };
test.skip(process.env.QINGJUAN_E2E_DISPOSABLE !== "1" || !process.env.QINGJUAN_BACKEND_URL || !teacher.login || !teacher.password, "V3导入仅在运行器创建的临时数据库中验收");
test.setTimeout(120_000);
const createPath = "/api/v1/teacher/question-import-jobs";
const matchingCreate = (url: URL) => url.pathname === createPath;
async function login(page: Page) {
  await page.goto("/live/login"); await page.getByLabel("账号", { exact: true }).fill(teacher.login!); await page.getByLabel("密码", { exact: true }).fill(teacher.password!); await page.getByRole("button", { name: "登录", exact: true }).click(); await expect(page.getByTestId("live-identity")).toBeVisible();
}
function jsonZip(value: unknown) {
  const bytes = Buffer.from(JSON.stringify(value)), name = Buffer.from("questions.json"); let crc = 0xffffffff;
  for (const b of bytes) { crc ^= b; for (let k = 0; k < 8; k++) crc = crc & 1 ? 0xedb88320 ^ (crc >>> 1) : crc >>> 1; }
  crc = (crc ^ 0xffffffff) >>> 0;
  const local = Buffer.alloc(30), central = Buffer.alloc(46), end = Buffer.alloc(22);
  local.writeUInt32LE(0x04034b50); local.writeUInt16LE(20, 4); local.writeUInt16LE(0x800, 6); local.writeUInt32LE(crc, 14); local.writeUInt32LE(bytes.length, 18); local.writeUInt32LE(bytes.length, 22); local.writeUInt16LE(name.length, 26);
  central.writeUInt32LE(0x02014b50); central.writeUInt16LE(20, 4); central.writeUInt16LE(20, 6); central.writeUInt16LE(0x800, 8); central.writeUInt32LE(crc, 16); central.writeUInt32LE(bytes.length, 20); central.writeUInt32LE(bytes.length, 24); central.writeUInt16LE(name.length, 28);
  end.writeUInt32LE(0x06054b50); end.writeUInt16LE(1, 8); end.writeUInt16LE(1, 10); end.writeUInt32LE(central.length + name.length, 12); end.writeUInt32LE(local.length + name.length + bytes.length, 16);
  return Buffer.concat([local, name, bytes, central, name, end]);
}
async function fixture(page: Page, version = 3) {
  const tag = `V3-${randomUUID().slice(0, 8)}`, point = await pointFor(page, "科学", tag);
  const nodes = (await (await page.request.get("/api/v1/teacher/knowledge-nodes")).json()).items as KnowledgeNode[], map = new Map(nodes.map((n) => [n.id, n]));
  let book = point; while (book.parentId) book = map.get(book.parentId)!;
  const packageId = randomUUID(), questions = [{ importKey: "science-01", sourceNumber: "001", request: { defaultScore: 5, content: { questionType: "judge", subject: "科学", stem: [{ type: "text", text: `光在空气中沿直线传播。${tag}` }], options: [], blankCount: 0, referenceAnswer: "true", rubric: "", ...(version === 2 ? { knowledgePointIds: [point.id] } : {}) } } }];
  return { tag, point, book, packageId, file: { name: `${tag}.zip`, mimeType: "application/zip", buffer: jsonZip({ version, packageId, questions }) } };
}
async function selectBook(page: Page, data: Awaited<ReturnType<typeof fixture>>) {
  await page.goto("/live/teacher/questions"); await page.getByRole("button", { name: "批量导入", exact: true }).click(); const dialog = page.getByRole("dialog", { name: "批量导入题目", exact: true });
  for (const [label, option] of [["导入学科", "科学"], ["导入年级", "5年级"], ["导入册书", `${data.book.name} · ${data.book.publisher} ${data.book.edition}`]]) {
    const select = dialog.getByRole("combobox", { name: label!, exact: true }); await select.focus(); await select.press("ArrowDown"); await page.getByRole("option", { name: option!, exact: true }).click();
  }
  return dialog;
}
async function choose(page: Page, data: Awaited<ReturnType<typeof fixture>>) {
  const dialog = await selectBook(page, data);
  await dialog.getByTestId("question-import-upload").locator("input[type=file]").setInputFiles(data.file); await expect(dialog.getByText(data.file.name, { exact: true })).toBeVisible(); return dialog;
}
async function submit(page: Page) {
  const response = page.waitForResponse((r) => r.request().method() === "POST" && new URL(r.url()).pathname === createPath);
  await page.getByRole("dialog", { name: "批量导入题目", exact: true }).getByRole("button", { name: "确认导入", exact: true }).click(); return await response;
}

test("V3选择册书后上传，批次持久化，人工校对确认保持原题号，同包重放", async ({ page }) => {
  await login(page); const data = await fixture(page); let writes = 0;
  page.on("request", (r) => { if (r.method() === "POST" && matchingCreate(new URL(r.url()))) writes++; });
  await choose(page, data); expect(writes).toBe(0); const response = await submit(page); expect(response.status(), await response.text()).toBe(202); const result = await response.json() as ImportJobCreated;
  expect(result.job.bookId).toBe(data.book.id); expect(result.createdQuestionCount).toBe(1); const questionId = result.job.items[0]!.questionId!;
  await expect(page).toHaveURL(new RegExp(`/live/teacher/questions/imports/${result.job.id}$`)); await expect(page.getByRole("heading", { name: "导入批次校对", exact: true })).toBeVisible();
  const importedCard = page.locator('article[data-import-key="science-01"]'); await expect(importedCard).toBeVisible(); await page.reload(); await expect(importedCard.locator("details.review-correction > summary")).toBeVisible();
  for (const [width, height] of [[1280, 720], [1440, 900], [1920, 1080]]) { await page.setViewportSize({ width: width!, height: height! }); expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true); await page.screenshot({ path: `test-results/live-import-matching-${width}.png`, animations: "disabled" }); }
  await page.setViewportSize({ width: 1440, height: 900 }); await expect(importedCard.getByTestId("import-review-detail")).toHaveCount(0);
  await setKnowledgeNode(page, data.point, true, "题目知识点", importedCard); await importedCard.getByRole("button", { name: "确认此题", exact: true }).click();
  await expect(importedCard.getByRole("button", { name: "已确认", exact: true })).toBeDisabled(); expect(new URL(page.url()).pathname).toContain(result.job.id);
  const record = await (await page.request.get(`/api/v1/teacher/questions/${questionId}`)).json(); expect(record.status).toBe("active"); expect(record.content.knowledgePointIds).toEqual([data.point.id]);
  await choose(page, data); const replayResponse = await submit(page); expect(replayResponse.status()).toBe(200); const replay = await replayResponse.json() as ImportJobCreated; expect(replay.replayed).toBe(true); expect(replay.createdQuestionCount).toBe(0); expect(replay.job.id).toBe(result.job.id); expect(replay.job.items[0]!.questionId).toBe(questionId); expect(writes).toBe(2);
});

test("只读模拟推荐验证本地改题后过期，不调用已归档识图接口", async ({ page }) => {
  await login(page); const data = await fixture(page); await choose(page, data); const response = await submit(page); const result = await response.json() as ImportJobCreated, questionId = result.job.items[0]!.questionId!;
  let recognitionCalls = 0; page.on("request", (r) => { if (r.url().includes("/question-recognitions")) recognitionCalls++; });
  await page.route((url) => url.pathname === `/api/v1/teacher/questions/${questionId}`, async (route) => {
    if (route.request().method() !== "GET") return route.continue(); const upstream = await route.fetch(), row = await upstream.json();
    row.importMatching = { jobId: result.job.id, importKey: "science-01", sourceNumber: "001", bookId: data.book.id, runId: randomUUID(), basedOnUpdatedAt: row.updatedAt, status: "matched", suggestions: [{ knowledgePointId: data.point.id, path: [data.book.name, "验收单元", "第1课目录验收", data.point.name], reason: "只读UI夹具：匹配概念", evidence: "光在空气中沿直线传播" }], warnings: [], error: null, stale: false, matchingAvailable: true };
    await route.fulfill({ response: upstream, json: row });
  });
  await page.goto(`/live/teacher/questions/${questionId}/edit?status=draft&importJobId=${result.job.id}`); const panel = page.getByTestId("import-matching-context"); await expect(panel.getByText("题目依据：", { exact: true })).toBeVisible(); await expect(panel.getByText("待核对", { exact: true })).toBeVisible();
  await expect(panel.getByRole("button", { name: "采用所选知识点", exact: true })).toBeDisabled();
  await panel.locator("label.el-checkbox").first().click();
  await expect(panel.getByRole("button", { name: "采用所选知识点", exact: true })).toBeEnabled();
  await page.getByLabel("题干文字 1", { exact: true }).fill("已经改变题面，原建议不再适用。"); await expect(panel.getByText(/建议已过期：/)).toBeVisible(); await expect(panel.getByRole("button", { name: "采用所选知识点", exact: true })).toBeDisabled(); expect(recognitionCalls).toBe(0);
});

test("题库只提供版本3示例，上传版本2提示更换文件", async ({ page }) => {
  await login(page);
  const data = await fixture(page, 2), dialog = await choose(page, data);
  await expect(dialog.getByRole("link", { name: "下载版本3导入包示例", exact: true })).toHaveAttribute("href", "/templates/question-import-v3.zip");
  await expect(dialog.getByRole("radio")).toHaveCount(0);
  const rejected = await submit(page);
  expect(rejected.status()).toBe(422);
  expect(await rejected.json()).toMatchObject({ error: { code: "INVALID_IMPORT_PACKAGE", fieldErrors: [{ field: "version" }] } });
  await expect(dialog.getByText("版本2导入已停用，请使用版本3导入包", { exact: true }).first()).toBeVisible();
  await expect(dialog.getByText(data.file.name, { exact: true })).toBeVisible();
  await expect(dialog.getByRole("button", { name: "选择其他ZIP", exact: true })).toBeEnabled();
});

test("原生文件选择期间遇到会话核验，保留原ZIP与册书，核验完成后才允许提交", async ({ page }) => {
  await login(page); const data = await fixture(page);
  const dialog = await selectBook(page, data);
  let posts = 0;
  page.on("request", (r) => { if (r.method() === "POST" && matchingCreate(new URL(r.url()))) posts++; });
  const choosing = page.waitForEvent("filechooser");
  await dialog.getByRole("button", { name: "选择ZIP导入包", exact: true }).click();
  const chooser = await choosing;
  let release!: () => void;
  const held = new Promise<void>((resolve) => { release = resolve; });
  const isMe = (url: URL) => url.pathname === "/api/v1/me";
  await page.route(isMe, async (route) => { await held; await route.continue(); });
  try {
    const started = page.waitForRequest((r) => isMe(new URL(r.url())));
    await requestSessionCheck(page); await started;
    await expect(page.getByText("正在重新确认登录状态…", { exact: true })).toBeVisible();
    await chooser.setFiles(data.file);
    // The shell masks the workspace while checking, but the in-memory file must
    // still be received. Read the attached dialog without requiring visibility.
    const checkingDialog = page.getByRole("dialog", { name: "批量导入题目", exact: true, includeHidden: true });
    await expect(checkingDialog.getByText(data.file.name, { exact: true })).toBeAttached();
    await expect(checkingDialog.getByRole("button", { name: "确认导入", exact: true, includeHidden: true })).toBeDisabled();
    expect(posts).toBe(0);
  } finally { release(); }
  await expect(dialog.getByRole("button", { name: "确认导入", exact: true })).toBeEnabled();
  await page.unroute(isMe);
  const accepted = await submit(page); expect(accepted.status(), await accepted.text()).toBe(202);
  expect((await accepted.json() as ImportJobCreated).job.bookId).toBe(data.book.id);
  expect(posts).toBe(1);
});
