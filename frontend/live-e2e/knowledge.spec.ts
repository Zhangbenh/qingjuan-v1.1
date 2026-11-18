import { randomBytes } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";
import { pointFor, inputContent, knowledgeNodeRow, setKnowledgeNode } from "./knowledge-support";
import type { KnowledgeNode } from "../src/live/knowledge/types";
const teacher = { login: process.env.QINGJUAN_E2E_TEACHER_A_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_A_PASSWORD };
test.skip(process.env.QINGJUAN_E2E_DISPOSABLE !== "1" || !teacher.login || !teacher.password, "目录浏览器验收仅使用独立临时数据库");
test.setTimeout(120_000);
const suffix = randomBytes(4).toString("hex");
async function login(page: Page) { await page.goto("/live/login"); await page.getByLabel("账号", { exact: true }).fill(teacher.login!); await page.getByLabel("密码", { exact: true }).fill(teacher.password!); await page.getByRole("button", { name: "登录", exact: true }).click(); await expect(page.getByTestId("live-identity")).toBeVisible(); }
async function headers(page: Page) { const me = await page.request.get("/api/v1/me"), origin = new URL(page.url()).origin; return { "X-CSRF-Token": (await me.json()).csrfToken, Origin: origin, Referer: `${origin}/live/teacher/questions` }; }
async function create(page: Page, data: Record<string, unknown>): Promise<KnowledgeNode & { updatedAt: string }> { const response = await page.request.post("/api/v1/teacher/knowledge-nodes", { headers: await headers(page), data }); expect(response.status(), await response.text()).toBe(201); return response.json(); }
async function choose(page: Page, node: KnowledgeNode) { await setKnowledgeNode(page, node); }
async function save(page: Page) { await page.getByRole("button", { name: "保存题目", exact: true }).click(); await expect(page.getByText("已保存并重新读取。", { exact: true })).toBeVisible(); return new URL(page.url()).pathname.split("/").at(-2)!; }
test("同课多点、跨课跨单元与同名点都显示独立无空白标签，保存仅发送编号", async ({ page }) => {
  await login(page);
  const first = await pointFor(page, "科学", `同名点${suffix}`), second = await pointFor(page, "科学", `另一个点${suffix}`);
  const all = await page.request.get("/api/v1/teacher/knowledge-nodes"), nodes = (await all.json()).items as KnowledgeNode[];
  const lesson = nodes.find((node) => node.id === first.parentId)!, unit = nodes.find((node) => node.id === lesson.parentId)!;
  const nextUnit = await create(page, { nodeType: "unit", parentId: unit.parentId, name: `跨单元${suffix}` });
  const nextLesson = await create(page, { nodeType: "lesson", parentId: nextUnit.id, name: `第2课跨课${suffix}` });
  const sameName = await create(page, { nodeType: "point", parentId: nextLesson.id, name: first.name, contentScope: "project_extension", description: "同名不同归属验收" });
  await page.goto("/live/teacher/questions/new"); await page.getByRole("textbox", { name: "题目学科", exact: true }).fill("科学");
  await page.getByRole("combobox", { name: "编辑题型", exact: true }).press("Enter"); await page.getByRole("option", { name: "简答题", exact: true }).click(); await page.getByRole("dialog", { name: "切换题型", exact: true }).getByRole("button", { name: "确认", exact: true }).click();
  await page.getByRole("textbox", { name: "题干文字 1", exact: true }).fill(`多课目录${suffix}`);
  for (const node of [first, second, sameName]) await choose(page, node);
  const groups = page.locator(".knowledge-group"); await expect(groups.nth(0).locator(".el-tag")).toHaveCount(1); await expect(groups.nth(1).locator(".el-tag")).toHaveCount(2); await expect(groups.nth(2).locator(".el-tag")).toHaveCount(2); await expect(groups.nth(3).locator(".el-tag")).toHaveCount(3);
  expect((await groups.locator(".el-tag").allTextContents()).every((name) => !/\s|\//u.test(name))).toBe(true);
  const write = page.waitForRequest((request) => request.method() === "POST" && new URL(request.url()).pathname === "/api/v1/teacher/questions");
  const id = await save(page), input = (await write).postDataJSON().content; expect(new Set(input.knowledgePointIds)).toEqual(new Set([first.id, second.id, sameName.id])); expect(input).not.toHaveProperty("knowledgeTags"); expect(input).not.toHaveProperty("knowledgeGroups");
  await page.goto(`/live/teacher/questions?knowledgeNodeIds=${nextUnit.id}&knowledgeMatch=all`); await expect(page.getByRole("button", { name: "预览题目", exact: true })).toHaveCount(1);
  const row = page.locator(".el-table__body-wrapper tbody tr").first(); await expect(row.locator(`.el-tag[data-knowledge-id="${first.id}"]`)).toHaveText(first.name); await expect(row.locator(`.el-tag[data-knowledge-id="${sameName.id}"]`)).toHaveText(first.name); expect((await row.locator(".knowledge-tags .el-tag").allTextContents()).every((name) => !/\s|\//u.test(name))).toBe(true);
  await page.screenshot({ path: "test-results/live-knowledge-independent-tags.png", fullPage: true, animations: "disabled" });
  const record = await (await page.request.get(`/api/v1/teacher/questions/${id}`)).json(); expect(record.content.knowledgeGroups.points).toHaveLength(3);
});
test("停用旧关联未变可保存，删除后不能重新选入，卷内改点不回写题库", async ({ page }) => {
  await login(page); const first = await pointFor(page, "科学", `停用保留${suffix}`), second = await pointFor(page, "科学", `卷内替换${suffix}`);
  const q = await page.request.post("/api/v1/teacher/questions", { headers: await headers(page), data: { defaultScore: 5, content: { questionType: "essay", subject: "科学", stem: [{ type: "text", text: `停用继承${suffix}` }], options: [], blankCount: 0, referenceAnswer: "", rubric: "", knowledgePointIds: [first.id] } } }); expect(q.status()).toBe(201); const question = await q.json();
  const point = await (await page.request.get(`/api/v1/teacher/knowledge-nodes/${first.id}`)).json();
  const inactive = await page.request.patch(`/api/v1/teacher/knowledge-nodes/${first.id}`, { headers: await headers(page), data: { name: point.name, status: "inactive", sortOrder: point.sortOrder, description: point.description, boundary: point.boundary, sourceRefs: point.sourceRefs, contentScope: point.contentScope, expectedUpdatedAt: point.updatedAt } }); expect(inactive.status()).toBe(200);
  await page.goto(`/live/teacher/questions/${question.id}/edit`); await page.getByRole("textbox", { name: "题目评分说明", exact: true }).fill("停用关联原样保留"); await save(page);
  await setKnowledgeNode(page, first, false);
  const selector = page.getByRole("combobox", { name: "题目知识点", exact: true }); await selector.fill(first.name); await expect(knowledgeNodeRow(page, first.id).getByRole("checkbox")).toBeDisabled(); await selector.press("Escape");
  await choose(page, second); await save(page);
  const latest = await (await page.request.get(`/api/v1/teacher/questions/${question.id}`)).json(); expect(latest.content.knowledgePointIds).toEqual([second.id]);
  const createdPaper = await page.request.post("/api/v1/teacher/papers", { headers: await headers(page), data: { title: `副本知识点${suffix}`, subject: "科学", description: "", items: [{ paperItemId: null, clientItemKey: "one", sourceQuestionId: question.id, order: 1, score: 5, content: inputContent(latest.content) }] } }); expect(createdPaper.status()).toBe(201); const paper = (await createdPaper.json()).paper;
  const oldNode = await (await page.request.get(`/api/v1/teacher/knowledge-nodes/${second.id}`)).json();
  const rename = await page.request.patch(`/api/v1/teacher/knowledge-nodes/${second.id}`, { headers: await headers(page), data: { name: `目录已更名${suffix}`, status: oldNode.status, sortOrder: oldNode.sortOrder, description: oldNode.description, boundary: oldNode.boundary, sourceRefs: oldNode.sourceRefs, contentScope: oldNode.contentScope, expectedUpdatedAt: oldNode.updatedAt } }); expect(rename.status()).toBe(200);
  const frozenPaper = await (await page.request.get(`/api/v1/teacher/papers/${paper.id}`)).json(); expect(frozenPaper.items[0].content.knowledgeGroups.points[0].name).toBe(second.name);
  const third = await pointFor(page, "科学", `仅卷内${suffix}`);
  await page.goto(`/live/teacher/papers/${paper.id}/edit`); await expect(page.locator(".knowledge-group").nth(3).locator(".el-tag")).toHaveText(second.name); await setKnowledgeNode(page, { id: second.id, name: `目录已更名${suffix}` }, false); await choose(page, third);
  await page.getByRole("button", { name: "保存整卷", exact: true }).click(); await expect(page.getByText("整卷已保存并重新读取。", { exact: true })).toBeVisible();
  const finalQuestion = await (await page.request.get(`/api/v1/teacher/questions/${question.id}`)).json(); expect(finalQuestion.content.knowledgePointIds).toEqual([second.id]); const finalPaper = await (await page.request.get(`/api/v1/teacher/papers/${paper.id}`)).json(); expect(finalPaper.items[0].content.knowledgePointIds).toEqual([third.id]);
});
test("旧快照标签仅显示去空白，保存其他内容仍保留原快照", async ({ page }) => {
  const paperId = process.env.QINGJUAN_E2E_LEGACY_PAPER_ID;
  test.skip(!paperId, "旧快照须由独立运行器注入");
  await login(page);
  const before = await (await page.request.get(`/api/v1/teacher/papers/${paperId}`)).json();
  const original = ["五年级 上册", "第4课 测量力的大小", "摩擦 力"];
  expect(before.items[0].content.knowledgeTags).toEqual(original); expect(before.items[0].content.knowledgePointIds).toEqual([]);
  await page.goto(`/live/teacher/papers/${paperId}/edit`);
  const labels = ["五年级上册", "第4课测量力的大小", "摩擦力"];
  await expect(page.locator(".legacy-knowledge .el-tag")).toHaveText(labels); await expect(page.locator(".current-preview .knowledge-tags .el-tag")).toHaveText(labels);
  expect((await page.locator(".legacy-knowledge .el-tag").allTextContents()).every((name) => !/\s/u.test(name))).toBe(true);
  await page.getByRole("textbox", { name: "试卷名称", exact: true }).fill(`旧快照保留${suffix}`);
  const write = page.waitForRequest((request) => request.method() === "PUT" && new URL(request.url()).pathname === `/api/v1/teacher/papers/${paperId}`);
  await page.getByRole("button", { name: "保存整卷", exact: true }).click(); await expect(page.getByText("整卷已保存并重新读取。", { exact: true })).toBeVisible();
  const input = (await write).postDataJSON().items[0].content; expect(input.knowledgePointIds).toEqual([]); expect(input).not.toHaveProperty("knowledgeTags"); expect(input).not.toHaveProperty("knowledgeGroups");
  const after = await (await page.request.get(`/api/v1/teacher/papers/${paperId}`)).json(); expect(after.items[0].content.knowledgeTags).toEqual(original); expect(after.items[0].content).toEqual(before.items[0].content);
  await expect(page.locator(".legacy-knowledge .el-tag")).toHaveText(labels);
  await page.screenshot({ path: "test-results/live-knowledge-legacy-display.png", fullPage: true, animations: "disabled" });
});
