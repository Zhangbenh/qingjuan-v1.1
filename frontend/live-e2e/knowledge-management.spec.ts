import { randomBytes } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";
import { inputContent, pointFor } from "./knowledge-support";
import type { KnowledgeNode } from "../src/live/knowledge/types";

const teacher = { login: process.env.QINGJUAN_E2E_TEACHER_A_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_A_PASSWORD };
const other = { login: process.env.QINGJUAN_E2E_TEACHER_B_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_B_PASSWORD };
test.skip(process.env.QINGJUAN_E2E_DISPOSABLE !== "1" || ![teacher, other].every((account) => account.login && account.password), "知识目录管理验收仅使用独立临时数据库");
test.setTimeout(120_000);
const suffix = randomBytes(4).toString("hex");
type Node = KnowledgeNode & { updatedAt: string };

async function login(page: Page, account = teacher) {
  await page.goto("/live/login");
  await page.getByLabel("账号", { exact: true }).fill(account.login!);
  await page.getByLabel("密码", { exact: true }).fill(account.password!);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page.getByTestId("live-identity")).toBeVisible();
}
async function headers(page: Page) {
  const me = await page.request.get("/api/v1/me"), origin = new URL(page.url()).origin;
  return { "X-CSRF-Token": (await me.json()).csrfToken, Origin: origin, Referer: `${origin}/live/teacher/knowledge` };
}
async function node(page: Page, id: string): Promise<Node> {
  const response = await page.request.get(`/api/v1/teacher/knowledge-nodes/${id}`);
  expect(response.status(), await response.text()).toBe(200); return response.json();
}
async function patch(page: Page, id: string, values: Record<string, unknown>): Promise<Node> {
  const old = await node(page, id);
  const data = { name: old.name, sortOrder: old.sortOrder, status: old.status, ...(old.nodeType === "point" ? { description: old.description, contentScope: old.contentScope, boundary: old.boundary, sourceRefs: old.sourceRefs } : {}), ...values, expectedUpdatedAt: old.updatedAt };
  const response = await page.request.patch(`/api/v1/teacher/knowledge-nodes/${id}`, { headers: await headers(page), data });
  expect(response.status(), await response.text()).toBe(200); return response.json();
}
async function question(page: Page, subject: string, pointIds: string[], text: string) {
  const response = await page.request.post("/api/v1/teacher/questions", { headers: await headers(page), data: { defaultScore: 5, content: { questionType: "essay", subject, stem: [{ type: "text", text }], options: [], blankCount: 0, referenceAnswer: "依据观察结果说明。", rubric: "原有评分说明", knowledgePointIds: pointIds } } });
  expect(response.status(), await response.text()).toBe(201); return response.json();
}
async function open(page: Page, id: string, query = "") {
  const selected = await node(page, id);
  await page.goto(`/live/teacher/knowledge?nodeId=${id}${query}`);
  await expect(page.getByRole("heading", { name: "知识点管理", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: selected.name, exact: true })).toBeVisible();
}
function editor(page: Page) { return page.getByRole("dialog").filter({ has: page.getByRole("textbox", { name: "目录名称", exact: true }) }); }
async function saveDirectory(page: Page): Promise<Node> {
  const write = page.waitForResponse((response) => ["POST", "PATCH"].includes(response.request().method()) && new URL(response.url()).pathname.startsWith("/api/v1/teacher/knowledge-nodes"));
  await editor(page).getByRole("button", { name: "保存", exact: true }).click();
  const response = await write; expect(response.status(), await response.text()).toBeLessThan(300);
  const result = await response.json(); await expect(editor(page)).toHaveCount(0); return result;
}
async function decision(page: Page, choice: "取消切换" | "放弃修改" | "保存后切换") {
  const dialog = page.getByRole("dialog", { name: "还有未保存的修改", exact: true });
  await expect(dialog).toBeVisible(); await dialog.getByRole("button", { name: choice, exact: true }).click(); await expect(dialog).toBeHidden();
}
async function toggle(page: Page, action: "启用" | "停用"): Promise<Node> {
  await page.getByRole("button", { name: action, exact: true }).click();
  const button = page.getByRole("button", { name: `确认${action}`, exact: true }); await expect(button).toBeVisible();
  const write = page.waitForResponse((response) => response.request().method() === "PATCH" && new URL(response.url()).pathname.startsWith("/api/v1/teacher/knowledge-nodes/"));
  await button.click(); const response = await write; expect(response.status(), await response.text()).toBe(200); return response.json();
}

test("沿用教师外框，四层新增编辑、名称校验、编号复制与未保存保护", async ({ page, context }) => {
  await login(page); await page.goto("/live/teacher/classes"); await page.getByRole("navigation", { name: "真实服务导航", exact: true }).getByRole("link", { name: "知识点管理", exact: true }).click();
  await expect(page).toHaveURL(/\/live\/teacher\/knowledge/); await expect(page.getByTestId("live-sidebar")).toHaveCSS("background-color", "rgb(23, 50, 57)");
  await page.getByRole("button", { name: "新增册书", exact: true }).click();
  await page.getByRole("textbox", { name: "目录名称", exact: true }).fill(`目录册书${suffix}`);
  await page.getByRole("textbox", { name: "册书学科", exact: true }).fill(`目录科学${suffix}`);
  await page.getByRole("textbox", { name: "出版社", exact: true }).fill("管理浏览器验收");
  await page.getByRole("textbox", { name: "教材版本", exact: true }).fill(suffix);
  await page.getByRole("spinbutton", { name: "年级", exact: true }).fill("5");
  const book = await saveDirectory(page);
  await page.getByRole("button", { name: /新增单元$/ }).click(); await page.getByRole("textbox", { name: "目录名称", exact: true }).fill(`目录单元${suffix}`); const unit = await saveDirectory(page);
  await page.getByRole("button", { name: /新增课时$/ }).click(); await page.getByRole("textbox", { name: "目录名称", exact: true }).fill(`第1课目录${suffix}`); const lesson = await saveDirectory(page);
  await page.getByRole("button", { name: /新增知识点$/ }).click(); await page.getByRole("textbox", { name: "目录名称", exact: true }).fill(`目录点${suffix}`); await page.getByRole("textbox", { name: "考查说明", exact: true }).fill("观察并记录可比较的证据。"); const point = await saveDirectory(page);
  expect(point.parentId).toBe(lesson.id); expect(lesson.parentId).toBe(unit.id); expect(unit.parentId).toBe(book.id);
  await page.getByRole("textbox", { name: "搜索目录", exact: true }).fill(point.name); await page.getByRole("button", { name: "查询目录", exact: true }).click();
  await expect(page.getByRole("tree", { name: "四层知识目录", exact: true }).locator("[data-knowledge-id]")).toHaveCount(4);
  for (const item of [book, unit, lesson, point]) await expect(page.locator(`[data-knowledge-id="${item.id}"]`).first()).toBeVisible();
  await context.grantPermissions(["clipboard-read", "clipboard-write"]); await page.getByRole("button", { name: "复制编号", exact: true }).click(); await expect.poll(() => page.evaluate(() => navigator.clipboard.readText())).toBe(point.id);
  await page.getByRole("button", { name: "编辑具体知识点", exact: true }).click(); await page.getByRole("textbox", { name: "目录名称", exact: true }).fill("有 空白"); await editor(page).getByRole("button", { name: "保存", exact: true }).click();
  await expect(editor(page)).toBeVisible(); expect((await node(page, point.id)).name).toBe(point.name);
  await page.getByRole("textbox", { name: "目录名称", exact: true }).fill(`${point.name}修改`); await editor(page).getByRole("button", { name: "取消", exact: true }).click(); await decision(page, "取消切换"); await expect(editor(page)).toBeVisible();
  await editor(page).getByRole("button", { name: "取消", exact: true }).click(); await decision(page, "放弃修改"); await expect(editor(page)).toHaveCount(0);
  await page.getByRole("button", { name: /新增同课知识点$/ }).click(); await page.getByRole("textbox", { name: "目录名称", exact: true }).fill(point.name); await page.getByRole("textbox", { name: "考查说明", exact: true }).fill("相同名称不应重复保存。");
  await editor(page).getByRole("button", { name: "保存", exact: true }).click(); await expect(editor(page)).toContainText("同一上级下已存在该名称");
  const catalog = await (await page.request.get("/api/v1/teacher/knowledge-nodes")).json(); expect(catalog.items.filter((item: Node) => item.parentId === lesson.id && item.name === point.name)).toHaveLength(1);
  // The open drawer still has the older catalog. A concurrently created sibling
  // must also be rejected by the server, preserving the entered form.
  const racingName = `并发重名${suffix}`; await page.getByRole("textbox", { name: "目录名称", exact: true }).fill(racingName);
  const concurrent = await page.request.post("/api/v1/teacher/knowledge-nodes", { headers: await headers(page), data: { nodeType: "point", parentId: lesson.id, name: racingName, contentScope: "project_extension", description: "另一窗口先创建的同名点。" } }); expect(concurrent.status(), await concurrent.text()).toBe(201);
  const rejected = page.waitForResponse((response) => response.request().method() === "POST" && new URL(response.url()).pathname === "/api/v1/teacher/knowledge-nodes"); await editor(page).getByRole("button", { name: "保存", exact: true }).click(); expect((await rejected).status()).toBe(409); await expect(page.getByRole("textbox", { name: "目录名称", exact: true })).toHaveValue(racingName);
  await editor(page).getByRole("button", { name: "取消", exact: true }).click(); await decision(page, "放弃修改");
  await page.getByRole("button", { name: "编辑具体知识点", exact: true }).click(); await page.getByRole("textbox", { name: "内容边界", exact: true }).fill("只比较可直接观察的现象。");
  // A modal drawer intentionally blocks pointer clicks on the sidebar. Browser
  // Back still exercises the real route-leave guard and its save-then-leave path.
  const leaving = page.goBack(); await decision(page, "保存后切换"); await leaving; await expect(page).toHaveURL(/\/live\/teacher\/classes$/); expect((await node(page, point.id)).boundary).toBe("只比较可直接观察的现象。");
  await open(page, point.id); await page.screenshot({ path: "test-results/knowledge-management-page.png", fullPage: true, animations: "disabled" });
  for (const width of [1440, 1280]) { await page.setViewportSize({ width, height: 900 }); expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true); }
});

test("启停祖先保留点字段，恢复不强启孩子，旧令牌拒绝且试卷快照不变", async ({ page }) => {
  await login(page); const subject = `启停科学${suffix}`, point = await pointFor(page, subject, `启停点${suffix}`), sibling = await pointFor(page, subject, `停用孩子${suffix}`);
  const rich = await patch(page, point.id, { sortOrder: 7, description: "完整考查说明", contentScope: "textbook_extension", boundary: "完整边界", sourceRefs: [{ title: "验收教材", url: "https://example.edu/science", location: "第7页" }] });
  await patch(page, sibling.id, { status: "inactive" });
  const q = await question(page, subject, [point.id], `历史保护${suffix}`);
  const created = await page.request.post("/api/v1/teacher/papers", { headers: await headers(page), data: { title: `知识目录副本${suffix}`, subject, description: "", items: [{ paperItemId: null, clientItemKey: "original", sourceQuestionId: q.id, order: 1, score: 5, content: inputContent(q.content) }] } }); expect(created.status(), await created.text()).toBe(201); const paper = (await created.json()).paper;
  const lesson = await node(page, point.parentId!); await open(page, lesson.id); await toggle(page, "停用");
  expect((await node(page, point.id)).status).toBe("active"); expect((await node(page, point.id)).effectiveActive).toBe(false);
  await open(page, lesson.id); await toggle(page, "启用"); expect((await node(page, sibling.id)).status).toBe("inactive"); expect((await node(page, point.id)).effectiveActive).toBe(true);
  await open(page, point.id); const disabled = await toggle(page, "停用");
  for (const key of ["name", "sortOrder", "description", "contentScope", "boundary", "sourceRefs"] as const) expect(disabled[key]).toEqual(rich[key]);
  await open(page, lesson.id); await toggle(page, "停用"); await open(page, point.id); const enabledChild = await toggle(page, "启用"); expect(enabledChild.status).toBe("active"); expect(enabledChild.effectiveActive).toBe(false);
  await open(page, lesson.id); await toggle(page, "启用"); await open(page, point.id);
  await page.getByRole("button", { name: "编辑具体知识点", exact: true }).click(); await page.getByRole("textbox", { name: "目录名称", exact: true }).fill(`保留草稿${suffix}`); await patch(page, point.id, { name: `并发名称${suffix}` });
  const conflict = page.waitForResponse((response) => response.request().method() === "PATCH" && new URL(response.url()).pathname.endsWith(point.id)); await editor(page).getByRole("button", { name: "保存", exact: true }).click(); expect((await conflict).status()).toBe(409); await expect(page.getByRole("textbox", { name: "目录名称", exact: true })).toHaveValue(`保留草稿${suffix}`);
  expect((await node(page, point.id)).name).toBe(`并发名称${suffix}`); const after = await (await page.request.get(`/api/v1/teacher/papers/${paper.id}`)).json(); expect(after.items[0].content).toEqual(paper.items[0].content);
  const kept = await (await page.request.get(`/api/v1/teacher/questions/${q.id}`)).json(); expect(kept.content.knowledgePointIds).toEqual([point.id]);
});

test("普通教师仅浏览共享目录与本人关联题，维护权限不泄露他人题目", async ({ page, browser }) => {
  await login(page); const subject = `权限科学${suffix}`, point = await pointFor(page, subject, `共享目录${suffix}`); const mine = await question(page, subject, [point.id], `维护者私题${suffix}`);
  const otherContext = await browser.newContext({ baseURL: new URL(page.url()).origin }); const otherPage = await otherContext.newPage();
  try {
    await login(otherPage, other); const owned = await question(otherPage, subject, [point.id], `普通教师本人题${suffix}`); await open(otherPage, point.id, "&tab=questions");
    for (const name of ["新增册书", "编辑具体知识点", "新增同课知识点", "停用", "启用"]) await expect(otherPage.getByRole("button", { name: new RegExp(name + "$") })).toHaveCount(0);
    await expect(otherPage.locator(".el-table__body-wrapper")).toContainText(`普通教师本人题${suffix}`); await expect(otherPage.locator(".el-table__body-wrapper")).not.toContainText(`维护者私题${suffix}`);
    expect((await otherPage.request.get(`/api/v1/teacher/questions/${mine.id}`)).status()).toBe(404);
    const usage = await (await otherPage.request.get(`/api/v1/teacher/knowledge-nodes/${point.id}/usage`)).json(); expect(usage.catalogQuestions).toBeNull(); expect(usage.myQuestions.total).toBe(1);
    await otherPage.getByRole("button", { name: "编辑题目", exact: true }).click(); await expect(otherPage).toHaveURL(new RegExp(`/questions/${owned.id}/edit`)); await expect(otherPage.getByRole("button", { name: "保存题目", exact: true })).toBeVisible();
    const curatorUsage = await (await page.request.get(`/api/v1/teacher/knowledge-nodes/${point.id}/usage`)).json(); expect(curatorUsage.catalogQuestions.total).toBe(2); expect(curatorUsage.myQuestions.total).toBe(1);
  } finally { await otherContext.close(); }
});

test("关联题去重、预览与题目编辑回跳保留目录筛选和第二页", async ({ page }) => {
  await login(page); const subject = `回跳科学${suffix}`, first = await pointFor(page, subject, `回跳点${suffix}`), second = await pointFor(page, subject, `回跳同课点${suffix}`);
  for (let n = 1; n <= 21; n++) await question(page, subject, [first.id, second.id], `回跳题${suffix}-${String(n).padStart(2, "0")}`);
  const query = new URLSearchParams({ nodeId: first.parentId!, tab: "questions", keyword: first.name, availability: "active", questionKeyword: `回跳题${suffix}`, questionStatus: "active", questionPage: "2" });
  await page.goto(`/live/teacher/knowledge?${query}`); await expect(page.locator(".el-table__body-wrapper tbody tr")).toHaveCount(1);
  const usage = await (await page.request.get(`/api/v1/teacher/knowledge-nodes/${first.parentId}/usage`)).json(); expect(usage.myQuestions.total).toBe(21);
  await page.getByRole("button", { name: "预览题目", exact: true }).click(); const preview = page.getByRole("dialog", { name: "题目预览", exact: true }); await expect(preview).toBeVisible(); await expect(preview.locator(".knowledge-tags .el-tag")).toHaveCount(5); await page.keyboard.press("Escape"); await expect(preview).toBeHidden();
  await page.getByRole("button", { name: "编辑题目", exact: true }).click(); await expect(page.getByRole("link", { name: "← 知识点管理", exact: true })).toBeVisible();
  await page.getByRole("textbox", { name: "题目评分说明", exact: true }).fill("由目录返回上下文验收修改"); await page.getByRole("button", { name: "保存题目", exact: true }).click(); await expect(page.getByText("已保存并重新读取。", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "← 知识点管理", exact: true }).click(); await expect(page).toHaveURL((url) => url.pathname === "/live/teacher/knowledge" && [...query].every(([key, value]) => url.searchParams.get(key) === value));
  await expect(page.locator(".el-table__body-wrapper tbody tr")).toHaveCount(1); await expect(page.getByRole("textbox", { name: "搜索目录", exact: true })).toHaveValue(first.name); await expect(page.getByRole("textbox", { name: "关联题目关键词", exact: true })).toHaveValue(`回跳题${suffix}`);
});

test("目录已提交但同账号会话核验使响应迟到时，保留草稿并先核对而不重复创建", async ({ page }) => {
  await login(page); const subject = `迟到科学${suffix}`, point = await pointFor(page, subject, `迟到基点${suffix}`); await open(page, point.id);
  await page.getByRole("button", { name: /新增同课知识点$/ }).click();
  const name = `迟到创建${suffix}`; await page.getByRole("textbox", { name: "目录名称", exact: true }).fill(name); await page.getByRole("textbox", { name: "考查说明", exact: true }).fill("后端已提交，前端收到响应前发生同账号核验。");
  let release!: () => void, committed!: () => void, writes = 0;
  const released = new Promise<void>((resolve) => { release = resolve; }), submitted = new Promise<void>((resolve) => { committed = resolve; });
  await page.route("**/api/v1/teacher/knowledge-nodes", async (route) => {
    if (route.request().method() !== "POST") { await route.continue(); return; }
    writes++;
    const result = await route.fetch(); expect(result.status()).toBe(201); committed();
    await released; await route.fulfill({ response: result });
  });
  try {
    await editor(page).getByRole("button", { name: "保存", exact: true }).click(); await submitted;
    await page.evaluate(() => { const channel = new BroadcastChannel("qingjuan-live-session"); channel.postMessage({ type: "session-changed" }); channel.close(); });
    await expect(page.getByTestId("live-identity")).toHaveCount(0); release();
    await expect(page.getByTestId("live-identity")).toBeVisible();
    await expect(editor(page)).toContainText("尚未确认"); await expect(page.getByRole("textbox", { name: "目录名称", exact: true })).toHaveValue(name); await expect(editor(page).getByRole("button", { name: "保存", exact: true })).toBeDisabled();
    const catalog = await (await page.request.get("/api/v1/teacher/knowledge-nodes")).json(); expect(catalog.items.filter((item: Node) => item.parentId === point.parentId && item.name === name)).toHaveLength(1);
    await editor(page).getByRole("button", { name: "重新读取目录核对", exact: true }).click(); await expect(editor(page).getByRole("button", { name: "已核对，允许再次保存", exact: true })).toBeEnabled(); expect(writes).toBe(1);
  } finally { release(); await page.unrouteAll({ behavior: "wait" }); }
});
