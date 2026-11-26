import { requestSessionCheck } from "./session-sync";
import { pointFor, inputContent } from "./knowledge-support";
import { randomBytes } from "node:crypto";
import { test, expect, type Locator, type Page, type Request } from "@playwright/test";
import type { KnowledgeNode } from "../src/live/knowledge/types";
const baseURL = process.env.QINGJUAN_E2E_BASE_URL || "http://127.0.0.1:5180";
const teacher = { login: process.env.QINGJUAN_E2E_TEACHER_A_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_A_PASSWORD };
const teacherB = { login: process.env.QINGJUAN_E2E_TEACHER_B_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_B_PASSWORD };
const student = { login: process.env.QINGJUAN_E2E_STUDENT_LOGIN, password: process.env.QINGJUAN_E2E_STUDENT_PASSWORD };
test.skip(process.env.QINGJUAN_E2E_DISPOSABLE !== "1" || ![teacher, teacherB, student].every((c) => c.login && c.password), "真实试卷只使用临时库与环境注入账号");
test.setTimeout(120_000);
const suffix = randomBytes(4).toString("hex");
const isList = (url: URL) => url.pathname === "/api/v1/teacher/papers";
const isDetail = (url: URL) => /^\/api\/v1\/teacher\/papers\/[0-9a-f-]+$/.test(url.pathname);
async function login(page: Page, credentials = teacher) {
  await page.goto("/live/login"); await page.getByLabel("账号", { exact: true }).fill(credentials.login!); await page.getByLabel("密码", { exact: true }).fill(credentials.password!); await page.getByRole("button", { name: "登录", exact: true }).click(); await expect(page.getByTestId("live-identity")).toBeVisible();
}
async function headers(page: Page) { const response = await page.request.get("/api/v1/me"); return { "X-CSRF-Token": (await response.json()).csrfToken, Origin: baseURL, Referer: `${baseURL}/live/teacher/papers` }; }
async function confirm(page: Page, title: string) { await page.getByRole("dialog", { name: title, exact: true }).getByRole("button", { name: "确认", exact: true }).click(); }
async function read(page: Page, id: string) { const response = await page.request.get(`/api/v1/teacher/papers/${id}`); expect(response.status()).toBe(200); return response.json(); }
async function sources(page: Page, subject: string, types = ["single", "multiple", "judge", "blank", "essay"]) {
  const result = [], point = await pointFor(page, subject);
  for (const type of types) {
    const response = await page.request.post("/api/v1/teacher/questions", { headers: await headers(page), data: { defaultScore: 5, content: { questionType: type, subject, stem: [{ type: "text", text: `${subject}-${type}` }], options: ["single", "multiple"].includes(type) ? ["A", "B", "C", "D"].map((id) => ({ id, content: [{ type: "text", text: `选项${id}` }] })) : [], blankCount: type === "blank" ? 21 : 0, referenceAnswer: type === "multiple" ? ["A", "C"] : type === "single" ? "A" : type === "judge" ? "false" : type === "blank" ? Array.from({ length: 21 }, (_, i) => `答案${i + 1}`) : "简答参考", rubric: "依据证据评分", knowledgePointIds: [point.id] } } });
    expect(response.status()).toBe(201); result.push(await response.json());
  }
  return result;
}
async function pickerSources(page: Page, subject: string) {
  const firstPoint = await pointFor(page, subject, `组卷首支${suffix}`);
  const directory = await page.request.get("/api/v1/teacher/knowledge-nodes");
  expect(directory.status()).toBe(200);
  const { items } = await directory.json() as { items: KnowledgeNode[] };
  const firstLesson = items.find((item) => item.id === firstPoint.parentId);
  const unit = items.find((item) => item.id === firstLesson?.parentId);
  if (!unit || !firstLesson) throw new Error("组卷验收首支缺少上层目录");
  const authentication = await headers(page);
  async function node(data: Record<string, unknown>): Promise<KnowledgeNode> {
    const response = await page.request.post("/api/v1/teacher/knowledge-nodes", { headers: authentication, data });
    expect(response.status(), await response.text()).toBe(201);
    return response.json();
  }
  const secondLesson = await node({ nodeType: "lesson", parentId: unit.id, name: `组卷第二课${suffix}`, sortOrder: 2 });
  const secondPoint = await node({
    nodeType: "point", parentId: secondLesson.id, name: `组卷次支${suffix}`,
    contentScope: "project_extension", description: "独立临时数据库里的组卷验收。",
  });
  async function question(label: string, point: KnowledgeNode, status: "active" | "draft" = "active") {
    const stem = `选题清单${label}${suffix}`;
    const response = await page.request.post("/api/v1/teacher/questions", {
      headers: authentication,
      data: {
        status, defaultScore: 2,
        content: {
          questionType: "essay", subject, stem: [{ type: "text", text: stem }], options: [],
          blankCount: 0, referenceAnswer: "根据实验记录说明。", rubric: "", knowledgePointIds: [point.id],
        },
      },
    });
    expect(response.status(), await response.text()).toBe(201);
    const { id } = await response.json() as { id: string };
    return { id, stem };
  }
  const a = await question("甲", firstPoint);
  const b = await question("乙", secondPoint);
  const c = await question("丙", secondPoint);
  const draft = await question("待校对", secondPoint, "draft");
  return { unit, first: { lesson: firstLesson, point: firstPoint }, second: { lesson: secondLesson, point: secondPoint }, a, b, c, draft };
}
async function start(page: Page, title: string, subject: string) {
  await page.goto("/live/teacher/papers/new?subject=不应预填"); await expect(page.getByRole("textbox", { name: "试卷学科", exact: true })).toHaveValue(""); await page.getByRole("textbox", { name: "试卷名称", exact: true }).fill(title);
  await page.getByRole("textbox", { name: "试卷学科", exact: true }).fill(subject); await page.getByRole("textbox", { name: "试卷学科", exact: true }).press("Tab"); await expect(page.getByRole("button", { name: "确定学科", exact: true })).toBeDisabled();
}
async function save(page: Page) {
  await page.getByRole("button", { name: "保存整卷", exact: true }).click(); await expect(page).toHaveURL(/\/papers\/[0-9a-f-]+\/edit/); await expect(page.getByText("整卷已保存并重新读取。", { exact: true })).toBeVisible(); return new URL(page.url()).pathname.split("/").at(-2)!;
}
async function openPicker(page: Page) {
  await page.getByRole("button", { name: "从题库选题", exact: true }).click();
  const picker = page.getByRole("dialog", { name: "从题库选题", exact: true });
  await expect(picker).toBeVisible();
  return picker;
}
function batchButton(picker: Locator, count: number) {
  return picker.getByRole("button", { name: `将 ${count} 题加入卷末`, exact: true });
}
function paperQuestionCount(picker: Locator, count: number) {
  return picker.getByText(`本卷已有 ${count} 题`, { exact: true });
}
async function returnToPaper(picker: Locator) {
  await picker.getByRole("button", { name: "返回编排", exact: true }).click();
  await expect(picker).toBeHidden();
}
async function addAll(page: Page, count: number) {
  const picker = await openPicker(page);
  await expect(picker.getByRole("button", { name: "加入卷末", exact: true })).toHaveCount(count);
  const checks = picker.getByRole("checkbox", { name: /^选择题目/ });
  for (let i = 0; i < count; i++) {
    await checks.nth(i).press("Space");
    await expect(checks.nth(i)).toBeChecked();
  }
  await batchButton(picker, count).click();
  await expect(paperQuestionCount(picker, count)).toBeVisible();
  await returnToPaper(picker);
}
async function pngFile(page: Page, index = 1) {
  const encoded = await page.evaluate((n) => { const canvas = document.createElement("canvas"); canvas.width = 4; canvas.height = 4; const ctx = canvas.getContext("2d")!; ctx.fillStyle = `rgb(${n * 30},118,110)`; ctx.fillRect(0, 0, 4, 4); return canvas.toDataURL("image/png").split(",")[1]!; }, index);
  return { name: `paper-${index}.png`, mimeType: "image/png", buffer: Buffer.from(encoded, "base64") };
}

test("五型整卷与五张图、重复来源独立副本、保存两次和三个桌面尺寸", async ({ page }) => {
  await login(page); const subject = `五型-${suffix}`; const bank = await sources(page, subject); await start(page, `组卷闭环-${suffix}`, subject); await addAll(page, 5);
  for (let i = 0; i < 5; i++) {
    await page.getByRole("button", { name: `选择第${i + 1}题`, exact: true }).click(); await page.getByLabel("题干上传图片", { exact: true }).setInputFiles(await pngFile(page, i + 1)); await expect(page.locator(".asset-status").last()).toContainText("待上传");
  }
  await page.getByRole("button", { name: "选择第1题", exact: true }).click(); await expect(page.locator(".asset-status").last()).toContainText("待上传"); await page.getByRole("textbox", { name: "题干文字 1", exact: true }).fill(`只改卷内-${suffix}`); await page.getByRole("textbox", { name: "卷内题目分值", exact: true }).fill("0.29");
  const picker = await openPicker(page);
  await picker.getByRole("button", { name: "再次加入", exact: true }).first().click();
  await confirm(page, "重复来源题");
  await expect(paperQuestionCount(picker, 6)).toBeVisible();
  await returnToPaper(picker);
  await page.getByRole("textbox", { name: "移动目标题号", exact: true }).fill("1"); await page.getByRole("button", { name: "移至指定题号", exact: true }).click();
  const id = await save(page), first = await read(page, id); expect(first.items).toHaveLength(6); expect(new Set(first.items.map((i: any) => i.paperItemId)).size).toBe(6); expect(first.fullScore).toBe(25.29);
  expect(new Set(first.items.map((i: any) => i.content.questionType)).size).toBe(5); expect(new Set(first.items.flatMap((i: any) => i.content.stem.filter((b: any) => b.type === "image").map((b: any) => b.mediaId))).size).toBe(5);
  const repeated = first.items.filter((i: any) => i.sourceQuestionId === first.items[0].sourceQuestionId); expect(repeated.length).toBe(2); expect(repeated[0].paperItemId).not.toBe(repeated[1].paperItemId);
  const bankNow = await page.request.get(`/api/v1/teacher/questions/${bank.find((q: any) => q.id === first.items.find((i: any) => i.content.stem[0].text.startsWith("只改卷内")).sourceQuestionId).id}`); expect((await bankNow.json()).content.stem).toHaveLength(1);
  const selectedId = new URL(page.url()).searchParams.get("itemId"); expect(first.items.map((i: any) => i.paperItemId)).toContain(selectedId);
  await page.getByRole("textbox", { name: "试卷说明", exact: true }).fill("第二次整卷保存"); await save(page); const second = await read(page, id); expect(second.items.map((i: any) => i.paperItemId)).toEqual(first.items.map((i: any) => i.paperItemId));
  await page.reload(); await expect(page.getByRole("textbox", { name: "试卷说明", exact: true })).toHaveValue("第二次整卷保存"); expect(new URL(page.url()).searchParams.get("itemId")).toBe(selectedId);
  await page.getByRole("button", { name: "选择第2题", exact: true }).click();
  for (const [width, height] of [[1280, 720], [1440, 900], [1920, 1080]]) {
    await page.setViewportSize({ width: width!, height: height! }); expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    const button = await page.getByRole("button", { name: "保存整卷", exact: true }).boundingBox(); expect(button && button.y >= 0 && button.y + button.height <= height!).toBeTruthy(); await page.screenshot({ path: `test-results/live-paper-editor-${width}.png`, fullPage: true, animations: "disabled" });
  }
  await page.getByRole("button", { name: "复制为新草稿", exact: true }).click(); await confirm(page, "复制试卷"); await expect(page).not.toHaveURL(new RegExp(`/papers/${id}/edit`)); const copied = await read(page, new URL(page.url()).pathname.split("/").at(-2)!);
  expect(copied.items).toHaveLength(6); expect(copied.items.every((item: any) => !second.items.some((old: any) => old.paperItemId === item.paperItemId))).toBe(true); expect(copied.items.map((item: any) => item.sourceQuestionId)).toEqual(second.items.map((item: any) => item.sourceQuestionId));
});

test("跨知识目录保留待加入清单，单题与批量按卷末入卷并可确认重复", async ({ page }) => {
  await login(page);
  const subject = `组卷目录-${suffix}`;
  const fixture = await pickerSources(page, subject);
  await start(page, `目录选题-${suffix}`, subject);
  const picker = await openPicker(page);
  const directory = picker.getByRole("navigation", { name: "知识目录", exact: true });
  const browser = picker.getByTestId("question-bank-scroll");
  const navButton = (node: KnowledgeNode) => directory.getByRole("button", { name: node.name, exact: true });
  const row = (source: typeof fixture.a) => browser.locator(`[data-question-id="${source.id}"]`);
  const checkbox = (source: typeof fixture.a) => row(source).getByRole("checkbox", { name: `选择题目${source.stem}`, exact: true });
  async function selectBranch(branch: typeof fixture.first) {
    await navButton(fixture.unit).click();
    await navButton(branch.lesson).click();
    await navButton(branch.point).click();
  }

  await selectBranch(fixture.first);
  await checkbox(fixture.a).press("Space");
  await expect(checkbox(fixture.a)).toBeChecked();
  await selectBranch(fixture.second);
  await checkbox(fixture.b).press("Space");
  await expect(checkbox(fixture.b)).toBeChecked();
  await expect(row(fixture.c)).toBeVisible();
  await expect(row(fixture.draft)).toHaveCount(0);
  await expect(batchButton(picker, 2)).toBeEnabled();
  await returnToPaper(picker);
  await expect(page.locator(".paper-queue-row")).toHaveCount(0);

  await openPicker(page);
  await selectBranch(fixture.first);
  await expect(checkbox(fixture.a)).toBeChecked();
  await selectBranch(fixture.second);
  await expect(checkbox(fixture.b)).toBeChecked();
  await row(fixture.c).getByRole("button", { name: "加入卷末", exact: true }).click();
  await expect(paperQuestionCount(picker, 1)).toBeVisible();
  await expect(checkbox(fixture.b)).toBeChecked();
  await expect(row(fixture.c).getByText("已入卷 · 第 1 题", { exact: true })).toBeVisible();

  await picker.getByRole("button", { name: "查看清单", exact: true }).click();
  const waitingRows = picker.getByTestId("paper-picker-selection").getByRole("listitem");
  await expect(waitingRows).toHaveCount(2);
  await expect(waitingRows.nth(0)).toContainText(fixture.a.stem);
  await expect(waitingRows.nth(1)).toContainText(fixture.b.stem);
  await batchButton(picker, 2).click();
  await expect(paperQuestionCount(picker, 3)).toBeVisible();
  await expect(row(fixture.b).getByText("已入卷 · 第 3 题", { exact: true })).toBeVisible();

  await selectBranch(fixture.first);
  await expect(row(fixture.a).getByText("已入卷 · 第 2 题", { exact: true })).toBeVisible();
  await expect(checkbox(fixture.a)).toHaveCount(0);
  await row(fixture.a).getByRole("button", { name: "再次加入", exact: true }).click();
  const repeat = page.getByRole("dialog", { name: "重复来源题", exact: true });
  await repeat.getByRole("button", { name: "取消", exact: true }).click();
  await expect(paperQuestionCount(picker, 3)).toBeVisible();
  await row(fixture.a).getByRole("button", { name: "再次加入", exact: true }).click();
  await confirm(page, "重复来源题");
  await expect(paperQuestionCount(picker, 4)).toBeVisible();
  await expect(row(fixture.a).getByText("已入卷 · 第 2、4 题", { exact: true })).toBeVisible();
  await returnToPaper(picker);

  await expect(page.locator(".paper-queue-row .queue-stem")).toHaveText([fixture.c.stem, fixture.a.stem, fixture.b.stem, fixture.a.stem]);
  const paper = await read(page, await save(page));
  expect(paper.items.map((item: { sourceQuestionId: string }) => item.sourceQuestionId)).toEqual([fixture.c.id, fixture.a.id, fixture.b.id, fixture.a.id]);
  expect(paper.items[1].paperItemId).not.toBe(paper.items[3].paperItemId);
});

test("空草稿、整卷预览URL、复制新编号、归档不可恢复和删除不先保存", async ({ page }) => {
  await login(page); await start(page, `生命周期-${suffix}`, `周期-${suffix}`); const id = await save(page); expect((await read(page, id)).items).toHaveLength(0);
  await page.getByRole("button", { name: "复制为新草稿", exact: true }).click(); await confirm(page, "复制试卷"); await expect(page).not.toHaveURL(new RegExp(`/papers/${id}/edit`)); const copyId = new URL(page.url()).pathname.split("/").at(-2)!; expect(copyId).not.toBe(id); expect((await read(page, copyId)).status).toBe("draft");
  await page.getByRole("button", { name: "归档试卷", exact: true }).click(); await confirm(page, "归档试卷"); await expect(page.getByText("试卷已归档，不能恢复。如需修改，请复制为新草稿。", { exact: true })).toBeVisible(); await expect(page.getByRole("button", { name: "保存整卷", exact: true })).toHaveCount(0); await expect(page.getByRole("button", { name: /恢复/ })).toHaveCount(0);
  await page.getByRole("button", { name: "复制为新草稿", exact: true }).click(); await confirm(page, "复制试卷"); await expect(page.getByRole("button", { name: "保存整卷", exact: true })).toBeEnabled();
  let puts = 0; page.on("request", (r) => { if (r.method() === "PUT" && isDetail(new URL(r.url()))) puts++; }); await page.getByRole("textbox", { name: "试卷名称", exact: true }).fill("未保存的删除输入"); await page.getByRole("button", { name: "删除草稿", exact: true }).click(); await confirm(page, "删除试卷草稿"); await expect(page).toHaveURL(/\/live\/teacher\/papers\?/); expect(puts).toBe(0);
  await page.goto(`/live/teacher/papers?keyword=${suffix}&status=all&pageSize=1&page=2`); await expect(page.getByRole("button", { name: "预览试卷", exact: true })).toHaveCount(1); let reads = 0; const count = (request: Request) => { if (request.method() === "GET" && isList(new URL(request.url()))) reads++; }; page.on("request", count);
  await page.getByRole("button", { name: "预览试卷", exact: true }).click(); await expect(page.getByRole("dialog", { name: "整卷预览", exact: true })).toBeVisible(); await page.reload(); await expect(page.getByRole("dialog", { name: "整卷预览", exact: true })).toBeVisible(); reads = 0; await page.getByRole("dialog", { name: "整卷预览", exact: true }).getByRole("button", { name: "关闭此对话框", exact: true }).click(); expect(reads).toBe(0); page.off("request", count);
});

test("批量读取失败不部分加入、换科取消保稿、确认清本地与离开三选", async ({ page }) => {
  await login(page); const subject = `批量-${suffix}`; const bank = await sources(page, subject, ["essay", "judge"]); await start(page, `批量保护-${suffix}`, subject);
  const picker = await openPicker(page);
  const checks = picker.getByRole("checkbox", { name: /^选择题目/ });
  await expect(checks).toHaveCount(2);
  for (const check of await checks.all()) await check.press("Space");
  let fail = true; await page.route(`**/api/v1/teacher/questions/${bank[0].id}`, async (route) => { if (fail) { fail = false; await route.fulfill({ status: 503, json: { error: { code: "DEPENDENCY_UNAVAILABLE", message: "读取故障" } } }); } else await route.continue(); });
  await batchButton(picker, 2).click();
  await expect(picker.getByRole("alert")).toBeVisible();
  await expect(paperQuestionCount(picker, 0)).toBeVisible();
  await expect(checks.first()).toBeChecked();
  await batchButton(picker, 2).click();
  await expect(paperQuestionCount(picker, 2)).toBeVisible();
  await returnToPaper(picker);
  const id = await save(page); await page.getByRole("textbox", { name: "试卷学科", exact: true }).fill("数学"); await page.getByRole("textbox", { name: "试卷学科", exact: true }).press("Tab"); const change = page.getByRole("dialog", { name: "更换试卷学科", exact: true }); await change.getByRole("button", { name: "取消", exact: true }).click(); await expect(change).toBeHidden(); await expect(page.getByRole("textbox", { name: "试卷学科", exact: true })).toHaveValue(subject); await expect(page.locator(".paper-queue-row")).toHaveCount(2);
  await page.getByRole("textbox", { name: "试卷学科", exact: true }).fill("数学"); await page.getByRole("textbox", { name: "试卷学科", exact: true }).press("Tab"); await confirm(page, "更换试卷学科"); await expect(page.locator(".paper-queue-row")).toHaveCount(0); expect((await read(page, id)).items).toHaveLength(2);
  await page.getByRole("navigation", { name: "真实服务导航", exact: true }).getByRole("link", { name: "我的试卷", exact: true }).click(); await page.getByRole("button", { name: "取消切换", exact: true }).click(); await expect(page.getByRole("textbox", { name: "试卷学科", exact: true })).toHaveValue("数学");
  await page.getByRole("navigation", { name: "真实服务导航", exact: true }).getByRole("link", { name: "我的试卷", exact: true }).click(); await page.getByRole("button", { name: "保存后切换", exact: true }).click(); await expect(page).toHaveURL((url) => url.pathname === "/live/teacher/papers"); const updated = await read(page, id); expect(updated.subject).toBe("数学"); expect(updated.items).toHaveLength(0);
});

test("会话核验保稿与409旧基线，写成功读失败只重读，503整卷不重复写", async ({ page, context }) => {
  await login(page); await start(page, `恢复-${suffix}`, `恢复科-${suffix}`); const id = await save(page), original = await read(page, id); await page.getByRole("textbox", { name: "试卷名称", exact: true }).fill("本页草稿");
  const other = await context.newPage(); await other.goto(`/live/teacher/papers/${id}/edit`); await other.getByRole("textbox", { name: "试卷名称", exact: true }).fill("他窗新名称"); await save(other);
  const me = page.waitForResponse((r) => new URL(r.url()).pathname === "/api/v1/me"); await requestSessionCheck(page); await me; await expect(page.getByRole("textbox", { name: "试卷名称", exact: true })).toHaveValue("本页草稿");
  const update = page.waitForRequest((r) => r.method() === "PUT" && isDetail(new URL(r.url()))); await page.getByRole("button", { name: "保存整卷", exact: true }).click(); expect((await update).postDataJSON().expectedUpdatedAt).toBe(original.updatedAt); await expect(page.getByText(/当前输入已保留/)).toBeVisible();
  const deletion = page.waitForRequest((r) => r.method() === "DELETE"); await page.getByRole("button", { name: "删除草稿", exact: true }).click(); await confirm(page, "删除试卷草稿"); expect(new URL((await deletion).url()).searchParams.get("expectedUpdatedAt")).toBe(original.updatedAt); await expect(page.getByRole("textbox", { name: "试卷名称", exact: true })).toHaveValue("本页草稿");
  await page.getByRole("button", { name: "读取最新试卷", exact: true }).click(); await confirm(page, "读取最新试卷"); await expect(page.getByRole("textbox", { name: "试卷名称", exact: true })).toHaveValue("他窗新名称"); await other.close();
  let writes = 0, failRead = true; page.on("request", (r) => { if (r.method() === "PUT" && isDetail(new URL(r.url()))) writes++; }); await page.route((url) => isDetail(url), async (route) => { if (route.request().method() === "GET" && failRead) { failRead = false; await route.fulfill({ status: 503, json: { error: { code: "DEPENDENCY_UNAVAILABLE", message: "read failed" } } }); } else await route.continue(); });
  await page.getByRole("textbox", { name: "试卷说明", exact: true }).fill("保存成功后重读故障"); await page.getByRole("button", { name: "保存整卷", exact: true }).click(); await expect(page.getByText(/整卷已保存，但重新读取失败/)).toBeVisible(); await expect(page.getByRole("button", { name: "保存整卷", exact: true })).toBeDisabled(); await page.getByRole("button", { name: "读取最新试卷", exact: true }).click(); await expect(page.getByRole("button", { name: "保存整卷", exact: true })).toBeEnabled(); expect(writes).toBe(1);
  await page.route((url) => isDetail(url), async (route) => { if (route.request().method() !== "PUT") return route.continue(); await route.fetch(); await route.fulfill({ status: 503, json: { error: { code: "DEPENDENCY_UNAVAILABLE", message: "commit unknown" } } }); });
  await page.getByRole("textbox", { name: "试卷说明", exact: true }).fill("503确实保存的内容"); await page.getByRole("button", { name: "保存整卷", exact: true }).click(); await expect(page.getByText(/整卷保存结果尚未确认/)).toBeVisible(); await expect(page.getByRole("button", { name: "保存整卷", exact: true })).toBeDisabled(); expect(writes).toBe(2); await page.getByRole("button", { name: "读取最新试卷", exact: true }).click(); await confirm(page, "读取最新试卷"); await expect(page.getByRole("textbox", { name: "试卷说明", exact: true })).toHaveValue("503确实保存的内容"); expect(writes).toBe(2);
});

test("guard新建保存后注销失败保正式ID，坏映射不重复新建且重读可恢复", async ({ page }) => {
  await login(page); await start(page, `退出与映射-${suffix}`, `退出科-${suffix}`); let posts = 0, puts = 0; page.on("request", (r) => { if (r.method() === "POST" && isList(new URL(r.url()))) posts++; if (r.method() === "PUT" && isDetail(new URL(r.url()))) puts++; });
  await page.route("**/api/v1/auth/logout", (route) => route.abort("failed")); await page.getByRole("button", { name: "退出登录", exact: true }).click(); await page.getByRole("button", { name: "保存后切换", exact: true }).click(); await expect(page.getByText(/无法连接服务/).first()).toBeVisible(); await expect(page).toHaveURL(/\/papers\/[0-9a-f-]+\/edit/);
  await page.getByRole("textbox", { name: "试卷说明", exact: true }).fill("退出失败后继续编辑"); await save(page); expect(posts).toBe(1); expect(puts).toBe(1);
  const subject = `映射科-${suffix}`; await sources(page, subject, ["essay"]); await start(page, `映射损坏-${suffix}`, subject); await addAll(page, 1);
  await page.route((url) => isList(url), async (route) => { if (route.request().method() !== "POST") return route.continue(); const response = await route.fetch(); const body = await response.json(); await route.fulfill({ response, json: { ...body, itemIdMap: [] } }); });
  await page.getByRole("button", { name: "保存整卷", exact: true }).click(); await expect(page.getByText(/整卷保存结果尚未确认/)).toBeVisible(); await expect(page.getByRole("textbox", { name: "试卷名称", exact: true })).toHaveValue(`映射损坏-${suffix}`); await expect(page.getByRole("textbox", { name: "试卷名称", exact: true })).toBeDisabled(); await expect(page.getByRole("button", { name: "保存整卷", exact: true })).toBeDisabled(); expect(posts).toBe(2); await page.getByRole("button", { name: "读取最新试卷", exact: true }).click(); await confirm(page, "读取最新试卷"); await expect(page).toHaveURL(/\/papers\/[0-9a-f-]+\/edit/); await expect(page.getByRole("button", { name: "保存整卷", exact: true })).toBeEnabled(); expect(posts).toBe(2);
});

test("真实试卷按创建者隔离，学生不显示教师试卷入口", async ({ page, browser }) => {
  await login(page); await start(page, `隔离-${suffix}`, `隔离科-${suffix}`); const id = await save(page);
  for (const credentials of [teacherB, student]) {
    const context = await browser.newContext({ baseURL });
    try { const other = await context.newPage(); await login(other, credentials); const response = await context.request.get(`/api/v1/teacher/papers/${id}`); expect([403, 404]).toContain(response.status()); await other.goto(`/live/teacher/papers/${id}/edit`); if (credentials === student) { await expect(other).toHaveURL(/\/live\/student\/tasks$/); await expect(other.getByTestId("live-sidebar")).toHaveCount(0); } else { await expect(other.getByRole("textbox", { name: "试卷名称", exact: true })).toHaveCount(0); await expect(other.getByRole("button", { name: "保存整卷", exact: true })).toHaveCount(0); } }
    finally { await context.close(); }
  }
});
