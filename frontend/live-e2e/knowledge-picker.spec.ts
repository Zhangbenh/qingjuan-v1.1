import { randomBytes } from "node:crypto";
import { expect, test, type Page, type Request } from "@playwright/test";
import { inputContent, knowledgeNodeRow, setKnowledgeNode } from "./knowledge-support";
import type { KnowledgeNode } from "../src/live/knowledge/types";

const teacher = { login: process.env.QINGJUAN_E2E_TEACHER_A_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_A_PASSWORD };
test.skip(process.env.QINGJUAN_E2E_DISPOSABLE !== "1" || !teacher.login || !teacher.password, "知识点选择器仅在独立临时数据库验收");
test.setTimeout(120_000);
const suffix = randomBytes(4).toString("hex");
type Node = KnowledgeNode & { updatedAt: string };
async function login(page: Page) {
  await page.goto("/live/login"); await page.getByLabel("账号", { exact: true }).fill(teacher.login!); await page.getByLabel("密码", { exact: true }).fill(teacher.password!);
  await page.getByRole("button", { name: "登录", exact: true }).click(); await expect(page.getByTestId("live-identity")).toBeVisible();
}
async function headers(page: Page) {
  const me = await page.request.get("/api/v1/me"), origin = new URL(page.url()).origin;
  return { "X-CSRF-Token": (await me.json()).csrfToken, Origin: origin, Referer: `${origin}/live/teacher/questions` };
}
async function createNode(page: Page, data: Record<string, unknown>): Promise<Node> {
  const response = await page.request.post("/api/v1/teacher/knowledge-nodes", { headers: await headers(page), data });
  expect(response.status(), await response.text()).toBe(201); return response.json();
}
async function patchNode(page: Page, id: string, values: Record<string, unknown>): Promise<Node> {
  const response = await page.request.get(`/api/v1/teacher/knowledge-nodes/${id}`); expect(response.status()).toBe(200); const old = await response.json();
  const data = { name: old.name, sortOrder: old.sortOrder, status: old.status, ...(old.nodeType === "point" ? { contentScope: old.contentScope, description: old.description, boundary: old.boundary, sourceRefs: old.sourceRefs } : {}), ...values, expectedUpdatedAt: old.updatedAt };
  const saved = await page.request.patch(`/api/v1/teacher/knowledge-nodes/${id}`, { headers: await headers(page), data }); expect(saved.status(), await saved.text()).toBe(200); return saved.json();
}
async function question(page: Page, subject: string, ids: string[], stem: string) {
  const response = await page.request.post("/api/v1/teacher/questions", { headers: await headers(page), data: { defaultScore: 5, content: { questionType: "essay", subject, stem: [{ type: "text", text: stem }], options: [], blankCount: 0, referenceAnswer: "根据实验记录说明。", rubric: "保留原有评分说明", knowledgePointIds: ids } } });
  expect(response.status(), await response.text()).toBe(201); return response.json();
}
async function readQuestion(page: Page, id: string) { const response = await page.request.get(`/api/v1/teacher/questions/${id}`); expect(response.status()).toBe(200); return response.json(); }
async function openQuestion(page: Page, id: string) { await page.goto(`/live/teacher/questions/${id}/edit`); await expect(page.locator(".question-save-bar > span")).toHaveText("当前内容已读取"); }
function chips(page: Page) { return page.locator(".knowledge-selector .el-select__selection .el-tag"); }
function rows(page: Page) { return page.locator(".knowledge-options:visible .knowledge-option[data-knowledge-id]:visible"); }
async function expand(page: Page, node: Node) {
  const row = knowledgeNodeRow(page, node.id); await expect(row).toBeVisible();
  const item = row.locator(".."); if (await item.getAttribute("aria-expanded") !== "true") await row.locator(".knowledge-option-name").click();
}
async function clickRowEnd(page: Page, node: Node) {
  const row = knowledgeNodeRow(page, node.id); await expect(row).toBeVisible();
  const box = await row.boundingBox(); expect(box).not.toBeNull();
  // Use the empty end of the row, not the small caret, checkbox or label.
  await row.click({ position: { x: box!.width - 10, y: box!.height / 2 } });
}
async function saveQuestion(page: Page, id: string) {
  const write = page.waitForRequest((request) => request.method() === "PUT" && new URL(request.url()).pathname === `/api/v1/teacher/questions/${id}`);
  await page.getByRole("button", { name: "保存题目", exact: true }).click(); await expect(page.getByText("已保存并重新读取。", { exact: true })).toBeVisible(); return (await write).postDataJSON();
}
async function fixture(page: Page, tag: string) {
  const listed = { 排序: "语文", 查找: "数学", 筛选: "英语", 快照: "生物", 上限: "地理" } as Record<string, string>;
  const subject = listed[tag];
  if (!subject) throw new Error(`未知选择器验收标记：${tag}`);
  const point = (parentId: string, name: string, sortOrder = 1) => createNode(page, { nodeType: "point", parentId, name, sortOrder, contentScope: "project_extension", description: "仅用于独立临时数据库的选择器验收。" });
  // Create in a different order from the curriculum. Repeated local orders at
  // each level expose the former global sortOrder-only interleaving.
  const laterBook = await createNode(page, { nodeType: "book", parentId: null, name: `六年级上册${tag}${suffix}`, sortOrder: 2, subject, publisher: "E2E", edition: `${tag}六上${suffix}`, gradeLevel: 6, volume: "上册" });
  const book = await createNode(page, { nodeType: "book", parentId: null, name: `五年级上册${tag}${suffix}`, sortOrder: 1, subject, publisher: "E2E", edition: `${tag}五上${suffix}`, gradeLevel: 5, volume: "上册" });
  const laterUnit = await createNode(page, { nodeType: "unit", parentId: book.id, name: `第二单元${tag}${suffix}`, sortOrder: 2 });
  const unit = await createNode(page, { nodeType: "unit", parentId: book.id, name: `第一单元${tag}${suffix}`, sortOrder: 1 });
  const laterLesson = await createNode(page, { nodeType: "lesson", parentId: unit.id, name: `第2课${tag}${suffix}`, sortOrder: 2 });
  const lesson = await createNode(page, { nodeType: "lesson", parentId: unit.id, name: `第1课风的作用${tag}${suffix}`, sortOrder: 1 });
  const crossLesson = await createNode(page, { nodeType: "lesson", parentId: laterUnit.id, name: `第1课跨单元${tag}${suffix}`, sortOrder: 1 });
  const lastUnit = await createNode(page, { nodeType: "unit", parentId: laterBook.id, name: `第一单元${tag}${suffix}`, sortOrder: 1 });
  const lastLesson = await createNode(page, { nodeType: "lesson", parentId: lastUnit.id, name: `第1课跨册书${tag}${suffix}`, sortOrder: 1 });
  const windIds = await Promise.all([1, 2, 3].map((i) => point(lesson.id, `待定风点${tag}${i}${suffix}`)));
  windIds.sort((a, b) => b.id.localeCompare(a.id));
  const wind: Node[] = [];
  for (const [i, name] of ["风的搬运作用", "风的沉积作用", "风作用的模拟实验"].entries()) wind.push(await patchNode(page, windIds[i]!.id, { name: `${name}${tag}${suffix}`, sortOrder: [2, 3, 5][i] }));
  const sameName = `同名知识点${tag}${suffix}`;
  const later = await point(laterLesson.id, sameName), cross = await point(crossLesson.id, sameName), last = await point(lastLesson.id, `跨册书知识点${tag}${suffix}`);
  return { subject, book, laterBook, unit, laterUnit, lesson, laterLesson, crossLesson, lastUnit, lastLesson, wind, later, cross, last, points: [...wind, later, cross, last] };
}

test("四层目录、已选标签和四类分组按同一顺序显示，浏览搜索不写入或产生修改", async ({ page }) => {
  await login(page); const f = await fixture(page, "排序"), q = await question(page, f.subject, [...f.points].reverse().map((node) => node.id), `只浏览目录${suffix}`);
  // The server canonicalizes IDs; UI must not mistake this for curriculum order.
  expect(q.content.knowledgePointIds).not.toEqual(f.points.map((node) => node.id));
  const writes: string[] = [], track = (request: Request) => { if (["POST", "PUT", "PATCH", "DELETE"].includes(request.method())) writes.push(`${request.method()} ${new URL(request.url()).pathname}`); };
  page.on("request", track); await openQuestion(page, q.id);
  await expect(chips(page)).toHaveText(f.points.map((node) => node.name));
  const groups = page.locator(".knowledge-group");
  for (const [index, expected] of [[f.book, f.laterBook], [f.unit, f.laterUnit, f.lastUnit], [f.lesson, f.laterLesson, f.crossLesson, f.lastLesson], f.points].entries()) await expect(groups.nth(index).locator(".el-tag")).toHaveText(expected.map((node) => node.name));
  const selector = page.getByRole("combobox", { name: "题目知识点", exact: true }); await selector.press("Enter");
  const ordered = [f.book, f.unit, f.lesson, ...f.wind, f.laterLesson, f.later, f.laterUnit, f.crossLesson, f.cross, f.laterBook, f.lastUnit, f.lastLesson, f.last];
  await expect.poll(() => rows(page).evaluateAll((items) => items.map((item) => item.getAttribute("data-knowledge-id")))).toEqual(ordered.map((node) => node.id));
  // Keep the native popup and the independent groups visible in one viewport.
  await page.evaluate(() => window.scrollBy(0, -100));
  await page.locator(".knowledge-options:visible .el-select-dropdown__wrap").evaluate((element) => element.scrollTo({ top: 0 }));
  await page.screenshot({ path: "test-results/knowledge-picker-expanded-curriculum.png", animations: "disabled" });
  for (const query of [f.wind[2]!.name, "不存在的知识点", f.cross.name, ""]) { await selector.fill(query); await expect(chips(page)).toHaveText(f.points.map((node) => node.name)); }
  await selector.press("Escape"); await expect(page.locator(".question-save-bar > span")).toHaveText("当前内容已读取");
  expect(writes).toEqual([]); const after = await readQuestion(page, q.id); expect(after.content).toEqual(q.content); expect(after.updatedAt).toBe(q.updatedAt);
  await page.screenshot({ path: "test-results/knowledge-picker-curriculum-order.png", fullPage: true, animations: "disabled" });
  await page.locator(".question-editor-page > .back-link").click(); await expect(page).toHaveURL(/\/live\/teacher\/questions\?/); await expect(page.getByRole("dialog", { name: "还有未保存的修改", exact: true })).toHaveCount(0); expect(writes).toEqual([]); page.off("request", track);
});

test("目录没有误导复选框，名称与整行空白均可展开，知识点整行可跨课勾选", async ({ page }) => {
  await login(page); const f = await fixture(page, "查找"), q = await question(page, f.subject, [f.wind[0]!.id], `跨课多选${suffix}`); await openQuestion(page, q.id);
  const selector = page.getByRole("combobox", { name: "题目知识点", exact: true }); await selector.press("Enter");
  for (const node of [f.book, f.unit, f.lesson, f.laterUnit]) {
    const row = knowledgeNodeRow(page, node.id);
    await expect(row).toBeVisible(); await expect(row.locator(".el-checkbox")).toBeHidden();
    await expect.poll(async () => (await row.boundingBox())?.height ?? 0).toBeGreaterThanOrEqual(40);
  }
  await expect.poll(async () => (await knowledgeNodeRow(page, f.wind[0]!.id).boundingBox())?.height ?? 0).toBeGreaterThanOrEqual(40);
  await knowledgeNodeRow(page, f.unit.id).locator(".knowledge-option-name").click(); await expect(knowledgeNodeRow(page, f.lesson.id)).toBeHidden();
  await clickRowEnd(page, f.unit); await expect(knowledgeNodeRow(page, f.lesson.id)).toBeVisible();
  await knowledgeNodeRow(page, f.lesson.id).locator(".knowledge-option-name").click(); await expect(knowledgeNodeRow(page, f.wind[0]!.id)).toBeHidden();
  await clickRowEnd(page, f.lesson); await expect(knowledgeNodeRow(page, f.wind[0]!.id)).toBeVisible();
  await clickRowEnd(page, f.book); await expect(knowledgeNodeRow(page, f.unit.id)).toBeHidden();
  await knowledgeNodeRow(page, f.book.id).locator(".knowledge-option-name").click(); await expect(knowledgeNodeRow(page, f.unit.id)).toBeVisible();
  const lessonItem = knowledgeNodeRow(page, f.lesson.id).locator("..");
  await lessonItem.press("Space"); await expect(knowledgeNodeRow(page, f.wind[0]!.id)).toBeHidden();
  await lessonItem.press("Enter"); await expect(knowledgeNodeRow(page, f.wind[0]!.id)).toBeVisible();
  await expect(chips(page)).toHaveText([f.wind[0]!.name]); await expect(page.locator(".question-save-bar > span")).toHaveText("当前内容已读取");
  await expect(knowledgeNodeRow(page, f.cross.id)).toBeHidden(); await expand(page, f.laterUnit); await expand(page, f.crossLesson); await expect(knowledgeNodeRow(page, f.cross.id)).toBeVisible();
  await clickRowEnd(page, f.cross); await expect(chips(page)).toHaveText([f.wind[0]!.name, f.cross.name]);
  await knowledgeNodeRow(page, f.cross.id).locator(".knowledge-option-name").click(); await expect(chips(page)).toHaveText([f.wind[0]!.name]);
  await knowledgeNodeRow(page, f.cross.id).locator(".knowledge-option-name").click(); await expect(chips(page)).toHaveText([f.wind[0]!.name, f.cross.name]);
  await selector.fill(f.later.name);
  for (const item of [f.book, f.unit, f.laterLesson, f.later, f.laterUnit, f.crossLesson, f.cross]) await expect(knowledgeNodeRow(page, item.id)).toBeVisible();
  await knowledgeNodeRow(page, f.later.id).locator(".knowledge-option-name").click(); await selector.press("Escape");
  await expect(chips(page)).toHaveText([f.wind[0]!.name, f.later.name, f.cross.name]);
  const body = await saveQuestion(page, q.id); expect(new Set(body.content.knowledgePointIds)).toEqual(new Set([f.wind[0]!.id, f.later.id, f.cross.id])); expect(body.content).not.toHaveProperty("knowledgeGroups"); expect(body.content).not.toHaveProperty("knowledgeTags");
  const saved = await readQuestion(page, q.id); expect(saved.content.knowledgeGroups.points).toHaveLength(3); expect(saved.content.stem).toEqual(q.content.stem);
  await selector.fill(f.later.name); await page.screenshot({ path: "test-results/knowledge-picker-cross-lesson-search.png", animations: "disabled" }); await selector.press("Escape");
});

test("筛题模式各层可独立选择，任一与全部匹配保持原有含义", async ({ page }) => {
  await login(page); const f = await fixture(page, "筛选");
  await question(page, f.subject, [f.wind[0]!.id], `仅首课${suffix}`); await question(page, f.subject, [f.cross.id], `仅跨课${suffix}`); const both = await question(page, f.subject, [f.wind[0]!.id, f.cross.id], `跨课都有${suffix}`);
  await page.goto(`/live/teacher/questions?subject=${encodeURIComponent(f.subject)}`); await expect(page.getByRole("button", { name: "预览题目", exact: true })).toHaveCount(3);
  const filter = page.getByRole("combobox", { name: "知识点筛选", exact: true }); await filter.fill(f.unit.name);
  const unitRow = knowledgeNodeRow(page, f.unit.id); await expect(unitRow.locator(".el-checkbox")).toBeVisible();
  await unitRow.locator(".knowledge-option-name").click(); await expect(knowledgeNodeRow(page, f.lesson.id)).toBeHidden();
  await expect(unitRow.getByRole("checkbox")).not.toBeChecked(); await expect(chips(page)).toHaveCount(0);
  await clickRowEnd(page, f.unit); await expect(knowledgeNodeRow(page, f.lesson.id)).toBeVisible();
  await expect(unitRow.getByRole("checkbox")).not.toBeChecked(); await expect(chips(page)).toHaveCount(0);
  await filter.press("Escape"); if (await filter.getAttribute("aria-expanded") === "true") await filter.press("Escape");
  await setKnowledgeNode(page, f.unit, true, "知识点筛选"); await setKnowledgeNode(page, f.crossLesson, true, "知识点筛选");
  await expect(chips(page)).toHaveText([f.unit.name, f.crossLesson.name]);
  await page.getByRole("button", { name: "查询题目", exact: true }).click(); await expect(page.getByRole("button", { name: "预览题目", exact: true })).toHaveCount(3);
  let params = new URL(page.url()).searchParams; expect(new Set(params.get("knowledgeNodeIds")!.split(","))).toEqual(new Set([f.unit.id, f.crossLesson.id])); expect(params.get("knowledgeMatch")).toBe("any");
  await page.getByRole("combobox", { name: "知识点匹配方式", exact: true }).press("Enter"); await page.getByRole("option", { name: "匹配全部项", exact: true }).click(); await page.getByRole("button", { name: "查询题目", exact: true }).click();
  await expect(page.getByRole("button", { name: "预览题目", exact: true })).toHaveCount(1); await expect(page.locator(".stem-preview")).toHaveText(both.content.stem[0].text); params = new URL(page.url()).searchParams; expect(params.get("knowledgeMatch")).toBe("all");
  await page.reload(); await expect(chips(page)).toHaveText([f.unit.name, f.crossLesson.name]); await expect(page.getByRole("button", { name: "预览题目", exact: true })).toHaveCount(1);
});

test("停用旧点可保留和移除，目录更名或改排序不刷新卷内知识点快照", async ({ page }) => {
  await login(page); const f = await fixture(page, "快照"), chosen = f.wind.slice(0, 2), q = await question(page, f.subject, chosen.map((node) => node.id), `停用及历史${suffix}`);
  const created = await page.request.post("/api/v1/teacher/papers", { headers: await headers(page), data: { title: `选择器历史快照${suffix}`, subject: f.subject, description: "", items: [{ paperItemId: null, clientItemKey: "one", sourceQuestionId: q.id, order: 1, score: 5, content: inputContent(q.content) }] } }); expect(created.status(), await created.text()).toBe(201); const paper = (await created.json()).paper;
  const oldContent = paper.items[0].content;
  const changed = await patchNode(page, chosen[0]!.id, { name: `已更名的知识点${suffix}`, sortOrder: 50, status: "inactive" }); await patchNode(page, f.lesson.id, { name: `已更名的课时${suffix}`, sortOrder: 50 });
  await page.goto(`/live/teacher/papers/${paper.id}/edit`);
  const saveStatus = page.locator(".paper-bar").getByRole("status");
  const editQuestion = page.getByRole("button", { name: "编辑第1题", exact: true });
  const editor = page.getByRole("dialog", { name: "编辑第 1 题", exact: true });
  await expect(saveStatus).toHaveText("当前内容已读取");
  await editQuestion.click();
  await expect(chips(page)).toHaveText(chosen.map((node) => node.name));
  const selector = page.getByRole("combobox", { name: "题目知识点", exact: true }); await selector.fill(changed.name); await expect(knowledgeNodeRow(page, changed.id).getByRole("checkbox")).toBeChecked(); await selector.press("Escape");
  await expect(chips(page)).toHaveText(chosen.map((node) => node.name));
  await expect(editor.locator(".knowledge-group").nth(2).locator(".el-tag")).toHaveText(f.lesson.name);
  await editor.getByRole("button", { name: "完成编辑", exact: true }).click();
  await expect(editor).toBeHidden();
  await expect(saveStatus).toHaveText("当前内容已读取");
  await page.getByRole("button", { name: "修改试卷信息", exact: true }).click();
  const info = page.getByRole("dialog", { name: "修改试卷信息", exact: true });
  await info.getByRole("textbox", { name: "试卷说明", exact: true }).fill("只修改试卷说明");
  await info.getByRole("button", { name: "应用修改", exact: true }).click();
  await expect(info).toBeHidden();
  await page.getByRole("button", { name: "保存整卷", exact: true }).click();
  await expect(page.getByText("整卷已保存并重新读取。", { exact: true })).toBeVisible();
  const after = await (await page.request.get(`/api/v1/teacher/papers/${paper.id}`)).json();
  expect(after.items[0].content).toEqual(oldContent);
  await editQuestion.click();
  await expect(chips(page)).toHaveText(chosen.map((node) => node.name));
  await editor.getByRole("button", { name: "取消", exact: true }).click();
  await expect(editor).toBeHidden();
  await openQuestion(page, q.id); await expect(chips(page)).toHaveText([chosen[1]!.name, changed.name]); await page.getByRole("textbox", { name: "题目评分说明", exact: true }).fill("停用旧点保留"); await saveQuestion(page, q.id);
  await setKnowledgeNode(page, changed, false); await selector.fill(changed.name); await expect(knowledgeNodeRow(page, changed.id).getByRole("checkbox")).toBeDisabled(); await selector.press("Escape");
  await saveQuestion(page, q.id); expect((await readQuestion(page, q.id)).content.knowledgePointIds).toEqual([chosen[1]!.id]);
});

test("第二十一个知识点不能加入，已选二十项仍可移除", async ({ page }) => {
  await login(page); const f = await fixture(page, "上限"), points = [...f.wind];
  for (let i = 4; i <= 21; i++) points.push(await createNode(page, { nodeType: "point", parentId: f.lesson.id, name: `上限知识点${i}${suffix}`, sortOrder: i + 10, contentScope: "project_extension", description: "仅用于20项选择限制验收。" }));
  const q = await question(page, f.subject, points.slice(0, 20).map((node) => node.id), `二十点上限${suffix}`); await openQuestion(page, q.id); await expect(chips(page)).toHaveCount(20);
  const selector = page.getByRole("combobox", { name: "题目知识点", exact: true }); await selector.fill(points[20]!.name); const extra = knowledgeNodeRow(page, points[20]!.id).getByRole("checkbox");
  const bookRow = knowledgeNodeRow(page, f.book.id);
  await expect(bookRow.locator(".el-select-dropdown__item")).toHaveCSS("cursor", "pointer");
  await clickRowEnd(page, f.book); await expect(knowledgeNodeRow(page, points[20]!.id)).toBeHidden();
  await bookRow.locator(".knowledge-option-name").click(); await expect(knowledgeNodeRow(page, points[20]!.id)).toBeVisible();
  await expect(chips(page)).toHaveCount(20); await expect(page.locator(".question-save-bar > span")).toHaveText("当前内容已读取");
  if (await extra.isEnabled()) await knowledgeNodeRow(page, points[20]!.id).locator(".el-checkbox").click(); else await expect(extra).toBeDisabled();
  await expect(chips(page)).toHaveCount(20); await expect(extra).not.toBeChecked(); await selector.press("Escape"); await expect(page.locator(".question-save-bar > span")).toHaveText("当前内容已读取");
  await setKnowledgeNode(page, points[0]!, false); await expect(chips(page)).toHaveCount(19); await setKnowledgeNode(page, points[20]!); await expect(chips(page)).toHaveCount(20);
  const body = await saveQuestion(page, q.id); expect(body.content.knowledgePointIds).toHaveLength(20); expect(body.content.knowledgePointIds).not.toContain(points[0]!.id); expect(body.content.knowledgePointIds).toContain(points[20]!.id);
});
