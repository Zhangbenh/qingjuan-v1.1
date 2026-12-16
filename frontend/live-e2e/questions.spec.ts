import { requestSessionCheck } from "./session-sync";
import { chooseSubject, subjectField } from "./subject-select";
import { pointFor, selectPoint } from "./knowledge-support";
import { randomBytes } from "node:crypto";
import { test, expect, type Page, type Request } from "@playwright/test";
const baseURL = process.env.QINGJUAN_E2E_BASE_URL || "http://127.0.0.1:5180";
const teacher = { login: process.env.QINGJUAN_E2E_TEACHER_A_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_A_PASSWORD };
const teacherB = { login: process.env.QINGJUAN_E2E_TEACHER_B_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_B_PASSWORD };
const student = { login: process.env.QINGJUAN_E2E_STUDENT_LOGIN, password: process.env.QINGJUAN_E2E_STUDENT_PASSWORD };
test.skip(process.env.QINGJUAN_E2E_DISPOSABLE !== "1" || ![teacher, teacherB, student].every((c) => c.login && c.password), "真实题库仅使用临时库与环境注入账号");
test.setTimeout(120_000);
const suffix = randomBytes(4).toString("hex");
const isList = (url: URL) => url.pathname === "/api/v1/teacher/questions";
const isDetail = (url: URL) => /^\/api\/v1\/teacher\/questions\/[0-9a-f-]+$/.test(url.pathname);
async function login(page: Page, credentials = teacher) {
  await page.goto("/live/login"); await page.getByLabel("账号", { exact: true }).fill(credentials.login!); await page.getByLabel("密码", { exact: true }).fill(credentials.password!); await page.getByRole("button", { name: "登录", exact: true }).click(); await expect(page.getByTestId("live-identity")).toBeVisible(); if (credentials === teacher) await pointFor(page);
}
async function confirm(page: Page, title: string) { await page.getByRole("dialog", { name: title, exact: true }).getByRole("button", { name: "确认", exact: true }).click(); }
async function chooseType(page: Page, label: string) {
  await page.getByRole("combobox", { name: "编辑题型", exact: true }).press("Enter"); await page.getByRole("option", { name: label, exact: true }).click(); await confirm(page, "切换题型");
}
async function start(page: Page, stem: string, type = "简答题") {
  await page.goto("/live/teacher/questions/new?subject=不会自动填写");
  const subject = subjectField(page, "学科");
  await expect(subject).toContainText("科学");
  await expect(subject).not.toContainText("不会自动填写");
  await chooseSubject(subject, "科学");
  if (type !== "单选题") await chooseType(page, type);
  await page.getByRole("textbox", { name: "题干文字 1", exact: true }).fill(stem);
  await selectPoint(page);
}
async function fillOptions(page: Page) { for (const id of ["A", "B", "C", "D"]) await page.getByRole("textbox", { name: `选项${id}文字 1`, exact: true }).fill(`选项${id}`); }
async function save(page: Page) {
  await page.getByRole("button", { name: "保存题目", exact: true }).click();
  await expect(page).toHaveURL(/\/questions\/[0-9a-f-]+\/edit/);
  await expect(page.getByText("已保存并重新读取。", { exact: true })).toBeVisible();
  return new URL(page.url()).pathname.split("/").at(-2)!;
}
async function pngFile(page: Page, name = "fixture.png") {
  const encoded = await page.evaluate(() => { const canvas = document.createElement("canvas"); canvas.width = 4; canvas.height = 4; const ctx = canvas.getContext("2d")!; ctx.fillStyle = "#0f766e"; ctx.fillRect(0, 0, 4, 4); return canvas.toDataURL("image/png").split(",")[1]!; });
  return { name, mimeType: "image/png", buffer: Buffer.from(encoded, "base64") };
}
async function uploadSelection(page: Page, label: string, file: Awaited<ReturnType<typeof pngFile>>) {
  await page.getByLabel(`${label}上传图片`, { exact: true }).setInputFiles(file);
  await expect(page.locator(".asset-status").last()).toContainText("待上传");
}
async function read(page: Page, id: string) { const result = await page.request.get(`/api/v1/teacher/questions/${id}`); expect(result.status()).toBe(200); return result.json(); }

test("题库五型与图文闭环、归档恢复、筛选预览和三个桌面尺寸", async ({ page }) => {
  await login(page); const stem = `图文闭环-${suffix}`; await start(page, stem, "单选题"); await fillOptions(page);
  await page.getByRole("radio", { name: "A", exact: true }).press("Space");
  const file = await pngFile(page);
  await uploadSelection(page, "题干", file);
  await page.locator(".question-form > .el-card").nth(1).getByRole("button", { name: "添加文字", exact: true }).click();
  await page.getByRole("textbox", { name: "题干文字 3", exact: true }).fill("图片之后的文字");
  await uploadSelection(page, "选项A", { ...file, name: "option.png" });
  await expect(page.locator(".knowledge-group .el-tag")).toHaveCount(4);
  const id = await save(page), q = await read(page, id);
  expect(q.content.stem.map((block: { type: string }) => block.type)).toEqual(["text", "image", "text"]);
  expect(q.content.options[0].content.map((block: { type: string }) => block.type)).toEqual(["text", "image"]);
  expect(q.content.referenceAnswer).toBe("A");
  await page.reload(); await expect(page.getByRole("textbox", { name: "题干文字 3", exact: true })).toHaveValue("图片之后的文字");
  await expect(page.locator(".question-form img")).toHaveCount(2);
  for (const [width, height] of [[1280, 720], [1440, 900], [1920, 1080]]) {
    await page.setViewportSize({ width: width!, height: height! });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    const box = await page.getByRole("button", { name: "保存题目", exact: true }).boundingBox(); expect(box && box.y >= 0 && box.y + box.height <= height!).toBeTruthy();
    await expect.poll(() => page.locator(".question-form img").evaluateAll((nodes) => nodes.every((node) => (node as HTMLImageElement).complete && (node as HTMLImageElement).naturalWidth > 0))).toBe(true);
    await page.screenshot({ path: `test-results/live-question-editor-${width}.png`, fullPage: true, animations: "disabled" });
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole("button", { name: "归档题目", exact: true }).click(); await confirm(page, "归档题目");
  await expect(page.getByRole("textbox", { name: "题干文字 1", exact: true })).toBeDisabled();
  await expect(page.getByRole("button", { name: "保存题目", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "恢复后编辑", exact: true }).click(); await confirm(page, "恢复题目");
  await expect(page.getByRole("button", { name: "保存题目", exact: true })).toBeEnabled(); expect((await read(page, id)).status).toBe("active");
  for (const label of ["多选题", "判断题", "填空题", "简答题"]) {
    await start(page, `五型-${label}-${suffix}`, label);
    if (label === "多选题") { await fillOptions(page); await page.getByRole("checkbox", { name: "A", exact: true }).press("Space"); await page.getByRole("checkbox", { name: "C", exact: true }).press("Space"); }
    if (label === "判断题") await page.getByRole("radio", { name: "错误", exact: true }).press("Space");
    if (label === "填空题") {
      await page.getByLabel("空位数量", { exact: true }).fill("21"); await page.getByLabel("空位数量", { exact: true }).press("Tab");
      await page.getByRole("textbox", { name: "第1空参考答案", exact: true }).fill("首空");
      await page.getByRole("button", { name: "下一页", exact: true }).click(); await page.getByRole("textbox", { name: "第21空参考答案", exact: true }).fill("尾空");
    }
    const nextId = await save(page), body = await read(page, nextId);
    if (label === "多选题") expect(body.content.referenceAnswer).toEqual(["A", "C"]);
    if (label === "判断题") { expect(body.content.options).toEqual([]); expect(body.content.blankCount).toBe(0); expect(body.content.referenceAnswer).toBe("false"); }
    if (label === "填空题") { expect(body.content.referenceAnswer).toHaveLength(21); expect(body.content.referenceAnswer[20]).toBe("尾空"); await page.reload(); await expect(page.getByRole("textbox", { name: "第21空参考答案", exact: true })).toHaveValue("尾空"); }
    if (label === "简答题") expect(body.content.referenceAnswer).toBe("");
  }
  await page.goto(`/live/teacher/questions?keyword=${suffix}&subject=科学&status=all`); await expect(page.getByRole("button", { name: "预览题目", exact: true })).toHaveCount(5);
  let listReads = 0; const count = (request: Request) => { if (request.method() === "GET" && isList(new URL(request.url()))) listReads++; }; page.on("request", count);
  await page.getByRole("button", { name: "预览题目", exact: true }).first().click(); await expect(page.getByRole("dialog", { name: "题目预览", exact: true })).toBeVisible();
  await page.getByRole("dialog", { name: "题目预览", exact: true }).getByRole("button", { name: "关闭此对话框", exact: true }).click(); expect(listReads).toBe(0); page.off("request", count);
  await page.getByRole("button", { name: "预览题目", exact: true }).first().click(); await page.reload(); await expect(page.getByRole("dialog", { name: "题目预览", exact: true })).toBeVisible();
});

test("题库和图片按教师归属隔离，学生无题库或未分配图片权限", async ({ page, browser }) => {
  await login(page); const stem = `私有图题-${suffix}`; await start(page, stem); await uploadSelection(page, "题干", await pngFile(page)); const id = await save(page), body = await read(page, id); const mediaId = body.content.stem.find((b: { type: string }) => b.type === "image").mediaId;
  for (const credentials of [teacherB, student]) {
    const context = await browser.newContext({ baseURL });
    try {
      const other = await context.newPage(); await login(other, credentials);
      const response = await context.request.get(`/api/v1/teacher/questions/${id}`); expect([403, 404]).toContain(response.status());
      const image = await context.request.get(`/api/v1/media/${mediaId}/content`); expect([403, 404]).toContain(image.status()); expect(image.headers()["content-type"]).toContain("application/json");
      await other.goto(`/live/teacher/questions/${id}/edit`);
      if (credentials === student) { await expect(other).toHaveURL(/\/live\/student\/tasks$/); await expect(other.getByRole("link", { name: "题库", exact: true })).toHaveCount(0); }
      else { await expect(other.getByRole("button", { name: "保存题目", exact: true })).toHaveCount(0); await expect(other.getByText(stem, { exact: true })).toHaveCount(0); }
    } finally { await context.close(); }
  }
});

test("已上传图片复用，题目失败保留输入；写成功读失败只重读", async ({ page }) => {
  await login(page); const stem = `失败恢复-${suffix}`; await start(page, stem); await uploadSelection(page, "题干", await pngFile(page));
  let posts = 0, uploads = 0, failQuestion = true, failRead = true;
  page.on("request", (request) => { const url = new URL(request.url()); if (request.method() === "POST" && isList(url)) posts++; if (request.method() === "POST" && url.pathname === "/api/v1/teacher/media") uploads++; });
  await page.route((url) => isList(url), async (route) => { if (route.request().method() === "POST" && failQuestion) { failQuestion = false; await route.fulfill({ status: 422, json: { error: { code: "INVALID_QUESTION", message: "测试校验失败" }, traceId: "00000000-0000-4000-8000-000000000001" } }); } else await route.continue(); });
  await page.route((url) => isDetail(url), async (route) => { if (route.request().method() === "GET" && failRead) { failRead = false; await route.fulfill({ status: 503, json: { error: { code: "DEPENDENCY_UNAVAILABLE", message: "测试读取失败" }, traceId: "00000000-0000-4000-8000-000000000002" } }); } else await route.continue(); });
  await page.getByRole("button", { name: "保存题目", exact: true }).click(); await expect(page.getByText(/题目内容不符合题型规则/)).toBeVisible();
  await expect(page.getByRole("textbox", { name: "题干文字 1", exact: true })).toHaveValue(stem); expect(uploads).toBe(1);
  await page.getByRole("button", { name: "保存题目", exact: true }).click(); await expect(page.getByText(/已保存，但重新读取失败/)).toBeVisible();
  await expect(page.getByRole("button", { name: "保存题目", exact: true })).toBeDisabled(); expect(uploads).toBe(1); expect(posts).toBe(2);
  await page.getByRole("button", { name: "读取最新题目", exact: true }).click(); await expect(page.getByRole("button", { name: "保存题目", exact: true })).toBeEnabled(); expect(posts).toBe(2); expect(uploads).toBe(1);
});

test("会话核验保草稿且409不换基线，读取最新才放弃修改", async ({ page, context }) => {
  await login(page); await start(page, `并发题-${suffix}`); const id = await save(page); const original = await read(page, id);
  await page.getByRole("textbox", { name: "题干文字 1", exact: true }).fill("当前窗口草稿");
  const other = await context.newPage(); await other.goto(`/live/teacher/questions/${id}/edit`); await other.getByRole("textbox", { name: "题干文字 1", exact: true }).fill("其他窗口已保存"); await save(other);
  const me = page.waitForResponse((r) => new URL(r.url()).pathname === "/api/v1/me"); await requestSessionCheck(page); await me;
  await expect(page.getByRole("textbox", { name: "题干文字 1", exact: true })).toHaveValue("当前窗口草稿");
  const update = page.waitForRequest((request) => request.method() === "PUT" && isDetail(new URL(request.url())));
  await page.getByRole("button", { name: "保存题目", exact: true }).click(); expect((await update).postDataJSON().expectedUpdatedAt).toBe(original.updatedAt);
  await expect(page.getByText(/当前输入已保留/)).toBeVisible();
  await page.getByRole("button", { name: "读取最新题目", exact: true }).click(); await confirm(page, "读取最新题目");
  await expect(page.getByRole("textbox", { name: "题干文字 1", exact: true })).toHaveValue("其他窗口已保存");
});

test("新建在guard保存后注销失败，正式ID保留；切到new不会携带旧题", async ({ page }) => {
  await login(page); await start(page, `退出保留-${suffix}`);
  let posts = 0, puts = 0;
  page.on("request", (request) => { if (request.method() === "POST" && isList(new URL(request.url()))) posts++; if (request.method() === "PUT" && isDetail(new URL(request.url()))) puts++; });
  await page.route("**/api/v1/auth/logout", (route) => route.abort("failed"));
  await page.getByRole("button", { name: "退出登录", exact: true }).click(); await page.getByRole("button", { name: "保存后切换", exact: true }).click();
  await expect(page.getByText(/无法连接服务/).first()).toBeVisible();
  await expect(page).toHaveURL(/\/questions\/[0-9a-f-]+\/edit/); const id = new URL(page.url()).pathname.split("/").at(-2)!;
  await page.getByRole("textbox", { name: "题干文字 1", exact: true }).fill(`退出后修改-${suffix}`); await save(page); expect(posts).toBe(1); expect(puts).toBe(1); expect(new URL(page.url()).pathname).toContain(id);
  // Exercise the reused editor instance, rather than a full browser reload or a list-page remount.
  await page.evaluate(() => { history.pushState({ ...history.state, position: (history.state?.position ?? 0) + 1 }, "", "/live/teacher/questions/new?subject=不可预填"); window.dispatchEvent(new PopStateEvent("popstate", { state: history.state })); });
  await expect(page.getByRole("textbox", { name: "题干文字 1", exact: true })).toHaveValue("");
  const resetSubject = subjectField(page, "学科");
  await expect(resetSubject).toContainText("科学");
  await expect(resetSubject).not.toContainText("不可预填");
  await page.getByRole("textbox", { name: "题干文字 1", exact: true }).fill("新建核验草稿");
  const me = page.waitForResponse((response) => new URL(response.url()).pathname === "/api/v1/me"); await requestSessionCheck(page); await me;
  await expect(page.getByRole("textbox", { name: "题干文字 1", exact: true })).toHaveValue("新建核验草稿");
});

test("503写结果不明不自动重发，分值原文及图片校验在上传前完成", async ({ page }) => {
  await login(page); await start(page, `结果不明-${suffix}`, "单选题"); await fillOptions(page); await page.getByRole("radio", { name: "A", exact: true }).press("Space");
  let posts = 0, uploads = 0; page.on("request", (request) => { if (request.method() === "POST" && isList(new URL(request.url()))) posts++; if (request.method() === "POST" && new URL(request.url()).pathname === "/api/v1/teacher/media") uploads++; });
  await page.getByRole("textbox", { name: "题目默认分值", exact: true }).fill("1.001"); await page.getByRole("button", { name: "保存题目", exact: true }).click();
  await expect(page.getByRole("textbox", { name: "题目默认分值", exact: true })).toHaveValue("1.001"); await expect(page.getByText(/默认分值须大于0/)).toBeVisible(); expect(posts).toBe(0); expect(uploads).toBe(0);
  await page.getByRole("textbox", { name: "题目默认分值", exact: true }).fill("0.29");
  const option = page.locator(".question-option-editor").first(); await option.getByRole("button", { name: "移除选项", exact: true }).click();
  await expect(page.getByRole("dialog", { name: "移除被引用选项", exact: true })).toBeVisible(); await page.getByRole("dialog", { name: "移除被引用选项", exact: true }).getByRole("button", { name: "取消", exact: true }).click();
  await expect(page.getByRole("radio", { name: "A", exact: true })).toBeChecked();
  await page.getByLabel("题干上传图片", { exact: true }).setInputFiles({ name: "too-big.png", mimeType: "image/png", buffer: Buffer.alloc(5 * 1024 * 1024 + 1) });
  await expect(page.locator(".asset-status").last()).toContainText("5MiB"); await page.getByRole("button", { name: "保存题目", exact: true }).click(); expect(posts).toBe(0); expect(uploads).toBe(0);
  await page.locator(".question-form > .el-card").nth(1).getByRole("button", { name: "移除块", exact: true }).last().click();
  await page.route((url) => isList(url), async (route) => {
    if (route.request().method() !== "POST") return route.continue();
    await route.fetch(); // Server really commits; response deliberately reports unavailable.
    await route.fulfill({ status: 503, json: { error: { code: "DEPENDENCY_UNAVAILABLE", message: "提交结果无法确认" }, traceId: "00000000-0000-4000-8000-000000000003" } });
  });
  await page.getByRole("button", { name: "保存题目", exact: true }).click(); await expect(page.getByText(/保存结果尚未确认/)).toBeVisible();
  await expect(page.getByRole("button", { name: "保存题目", exact: true })).toBeDisabled(); expect(posts).toBe(1);
  await page.getByRole("navigation", { name: "真实服务导航", exact: true }).getByRole("link", { name: "题库", exact: true }).click(); await page.getByRole("button", { name: "放弃修改", exact: true }).click();
  await expect(page.getByText(`结果不明-${suffix}`, { exact: true })).toBeVisible(); expect(posts).toBe(1);
  const confirmed = await page.request.get(`/api/v1/teacher/questions?keyword=${encodeURIComponent(`结果不明-${suffix}`)}`); expect((await confirmed.json()).items[0].defaultScore).toBe(0.29);
  await start(page, `上传不明-${suffix}`); await uploadSelection(page, "题干", await pngFile(page));
  await page.route("**/api/v1/teacher/media", async (route) => { await route.fetch(); await route.fulfill({ status: 503, json: { error: { code: "DEPENDENCY_UNAVAILABLE", message: "上传提交结果无法确认" }, traceId: "00000000-0000-4000-8000-000000000004" } }); });
  await page.getByRole("button", { name: "保存题目", exact: true }).click(); await expect(page.locator(".asset-status").last()).toContainText("上传结果未确认");
  expect(uploads).toBe(1); await page.getByRole("button", { name: "保存题目", exact: true }).click(); expect(uploads).toBe(1); expect(posts).toBe(1);
});
