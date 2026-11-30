import { expect, type Locator, type Page } from "@playwright/test";
import type { KnowledgeNode } from "../src/live/knowledge/types";
/** Test-only directory setup through the same curator API; never writes outside disposable E2E runs. */
export async function pointFor(page: Page, subject = "科学", name = "目录验收知识点"): Promise<KnowledgeNode> {
  if (process.env.QINGJUAN_E2E_DISPOSABLE !== "1") throw new Error("Knowledge fixtures require a disposable database");
  const response = await page.request.get("/api/v1/teacher/knowledge-nodes"); expect(response.status()).toBe(200);
  const nodes = (await response.json()).items as KnowledgeNode[];
  const map = new Map(nodes.map((node) => [node.id, node]));
  const bookOf = (node: KnowledgeNode) => { let current = node; while (current.parentId && map.has(current.parentId)) current = map.get(current.parentId)!; return current; };
  const existing = nodes.find((node) => node.nodeType === "point" && node.name === name && bookOf(node).subject === subject);
  if (existing) return existing;
  const me = await page.request.get("/api/v1/me"), origin = new URL(page.url()).origin;
  const headers = { "X-CSRF-Token": (await me.json()).csrfToken, Origin: origin, Referer: `${origin}/live/teacher/questions` };
  async function create(body: Record<string, unknown>): Promise<KnowledgeNode> { const saved = await page.request.post("/api/v1/teacher/knowledge-nodes", { headers, data: body }); expect(saved.status(), await saved.text()).toBe(201); const node = await saved.json(); nodes.push(node); map.set(node.id, node); return node; }
  const book = nodes.find((node) => node.nodeType === "book" && node.subject === subject && node.publisher === "E2E") ?? await create({ nodeType: "book", parentId: null, name: "五年级上册", subject, publisher: "E2E", edition: "验收版", gradeLevel: 5, volume: "上册" });
  const unit = nodes.find((node) => node.parentId === book.id && node.nodeType === "unit") ?? await create({ nodeType: "unit", parentId: book.id, name: "验收单元" });
  const lesson = nodes.find((node) => node.parentId === unit.id && node.nodeType === "lesson") ?? await create({ nodeType: "lesson", parentId: unit.id, name: "第1课目录验收" });
  return create({ nodeType: "point", parentId: lesson.id, name, contentScope: "project_extension", description: "仅用于独立临时数据库的浏览器验收。" });
}
/** Find the actual tree row rather than matching a duplicated point name. */
export function knowledgeNodeRow(page: Page, id: string) {
  return page.locator(`.knowledge-options:visible .knowledge-option[data-knowledge-id="${id}"]`).locator("xpath=ancestor::*[contains(concat(' ', normalize-space(@class), ' '), ' el-tree-node__content ')][1]");
}
export async function setKnowledgeNode(page: Page, node: Pick<KnowledgeNode, "id" | "name">, checked = true, label = "题目知识点", scope: Locator | Page = page) {
  const selector = scope.getByRole("combobox", { name: label, exact: true });
  await selector.fill(node.name);
  const row = knowledgeNodeRow(page, node.id), checkbox = row.getByRole("checkbox");
  // Element Plus visually renders the checkbox label; its native input has no
  // layout box. Click the same visible target a teacher uses, then verify state.
  if (await checkbox.isChecked() !== checked) await row.locator(".el-checkbox").click();
  await expect(checkbox).toBeChecked({ checked });
  await selector.press("Escape");
  // Select clears a nonempty search before closing on Escape.
  if (await selector.getAttribute("aria-expanded") === "true") await selector.press("Escape");
  await expect(selector).toHaveAttribute("aria-expanded", "false");
}
export async function selectPoint(page: Page, name = "目录验收知识点", label = "题目知识点") {
  const response = await page.request.get("/api/v1/teacher/knowledge-nodes"); expect(response.status()).toBe(200);
  const node = ((await response.json()).items as KnowledgeNode[]).find((item) => item.nodeType === "point" && item.name === name);
  expect(node, `Missing fixture point ${name}`).toBeTruthy();
  await setKnowledgeNode(page, node!, true, label);
}
export function inputContent(content: Record<string, unknown>) { const { knowledgeTags: _tags, knowledgeGroups: _groups, ...input } = content; return input; }
