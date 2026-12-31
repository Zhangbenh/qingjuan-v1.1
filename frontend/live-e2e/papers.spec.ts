import { requestSessionCheck } from "./session-sync";
import { chooseSubject, subjectField } from "./subject-select";
import { pointFor, inputContent } from "./knowledge-support";
import { randomBytes } from "node:crypto";
import { test, expect, type Locator, type Page, type Request, type Route } from "@playwright/test";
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
  for (let attempt = 0; attempt < 3; attempt++) {
    await page.goto("/live/login");
    await page.getByLabel("账号", { exact: true }).fill(credentials.login!);
    await page.getByLabel("密码", { exact: true }).fill(credentials.password!);
    await page.getByRole("button", { name: "登录", exact: true }).click();
    const identity = page.getByTestId("live-identity");
    try {
      await expect(identity).toBeVisible({ timeout: 8_000 });
      return;
    } catch (error) {
      const limited = await page.getByText(/请\s*\d+\s*秒后重试/).textContent().catch(() => "");
      const waitSeconds = Number(limited?.match(/(\d+)/)?.[1] ?? 0);
      if (!waitSeconds || attempt === 2) throw error;
      await page.waitForTimeout((waitSeconds + 1) * 1000);
    }
  }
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
  const tag = randomBytes(3).toString("hex");
  const firstPoint = await pointFor(page, subject, `组卷首支${suffix}${tag}`);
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
  const secondLesson = await node({ nodeType: "lesson", parentId: unit.id, name: `组卷第二课${suffix}${tag}`, sortOrder: 2 });
  const secondPoint = await node({
    nodeType: "point", parentId: secondLesson.id, name: `组卷次支${suffix}${tag}`,
    contentScope: "project_extension", description: "独立临时数据库里的组卷验收。",
  });
  async function question(label: string, point: KnowledgeNode, status: "active" | "draft" = "active") {
    const stem = `选题清单${label}${suffix}${tag}`;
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
  await page.goto("/live/teacher/papers/new?subject=不应预填");
  const dialog = page.getByRole("dialog", { name: "新建试卷", exact: true });
  await expect(paperField(dialog, "试卷名称")).toHaveValue("");
  const subjectField = paperField(dialog, "试卷学科");
  await expect(subjectField).toContainText("科学");
  await expect(subjectField).not.toContainText("不应预填");
  await expect(paperField(dialog, "试卷说明")).toHaveValue("");
  await paperField(dialog, "试卷名称").fill(title);
  await chooseSubject(subjectField, subject);
  await beginPaper(page, dialog);
}
function paperField(dialog: Locator, label: "试卷名称" | "试卷学科" | "试卷说明") {
  return label === "试卷学科" ? subjectField(dialog, label) : dialog.getByRole("textbox", { name: label, exact: true });
}
async function beginPaper(page: Page, dialog: Locator) {
  await dialog.getByRole("button", { name: "手动选题", exact: true }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByTestId("paper-picker")).toBeVisible();
}
async function openPaperInfo(page: Page) {
  await page.getByRole("button", { name: "修改试卷信息", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "修改试卷信息", exact: true });
  await expect(dialog).toBeVisible();
  return dialog;
}
async function applyPaperInfo(dialog: Locator) {
  await dialog.getByRole("button", { name: "应用修改", exact: true }).click();
  await expect(dialog).toBeHidden();
}
async function cancelEdit(dialog: Locator) {
  await dialog.getByRole("button", { name: "取消", exact: true }).click();
  await expect(dialog).toBeHidden();
}
async function editPaperInfo(page: Page, label: "试卷名称" | "试卷说明", value: string) {
  const dialog = await openPaperInfo(page);
  await paperField(dialog, label).fill(value);
  await applyPaperInfo(dialog);
}
async function paperAction(page: Page, name: "复制为新草稿" | "归档试卷" | "删除草稿") {
  await page.getByRole("button", { name: "更多", exact: true }).click();
  await page.getByRole("menuitem", { name, exact: true }).click();
}
async function openQuestion(page: Page, number: number) {
  await page.getByRole("button", { name: `编辑第${number}题`, exact: true }).click();
  const dialog = page.getByRole("dialog", { name: `编辑第 ${number} 题`, exact: true });
  await expect(dialog).toBeVisible();
  return dialog;
}
async function finishQuestion(dialog: Locator) {
  await dialog.getByRole("button", { name: "完成编辑", exact: true }).click();
  await expect(dialog).toBeHidden();
}
async function save(page: Page) {
  await page.getByRole("button", { name: "保存整卷", exact: true }).click(); await expect(page).toHaveURL(/\/papers\/[0-9a-f-]+\/edit/); await expect(page.getByText("整卷已保存并重新读取。", { exact: true })).toBeVisible(); return new URL(page.url()).pathname.split("/").at(-2)!;
}
function batchButton(picker: Locator, count: number) {
  return picker.getByRole("button", { name: `将 ${count} 题加入卷末`, exact: true });
}
function paperQuestionCount(picker: Locator, count: number) {
  return picker.getByText(`本卷已有 ${count} 题`, { exact: true });
}
async function addAll(page: Page, count: number) {
  const picker = page.getByTestId("paper-picker");
  await expect(picker.getByRole("button", { name: "加入卷末", exact: true })).toHaveCount(count);
  const checks = picker.getByRole("checkbox", { name: /^选择题目/ });
  for (let i = 0; i < count; i++) {
    await checks.nth(i).press("Space");
    await expect(checks.nth(i)).toBeChecked();
  }
  await batchButton(picker, count).click();
  await expect(paperQuestionCount(picker, count)).toBeVisible();
}
async function pngFile(page: Page, index = 1) {
  const encoded = await page.evaluate((n) => { const canvas = document.createElement("canvas"); canvas.width = 4; canvas.height = 4; const ctx = canvas.getContext("2d")!; ctx.fillStyle = `rgb(${n * 30},118,110)`; ctx.fillRect(0, 0, 4, 4); return canvas.toDataURL("image/png").split(",")[1]!; }, index);
  return { name: `paper-${index}.png`, mimeType: "image/png", buffer: Buffer.from(encoded, "base64") };
}

test("五型整卷与五张图、重复来源独立副本、保存两次和三个桌面尺寸", async ({ page }) => {
  await login(page); const subject = "语文"; const bank = await sources(page, subject); await start(page, `组卷闭环-${suffix}`, subject); await addAll(page, 5);
  const queue = page.getByRole("complementary", { name: "试卷缩略" });
  const firstCard = queue.locator(".paper-queue-row").first();
  await expect(queue.getByText("选项D", { exact: true })).toHaveCount(2);
  await expect(queue.getByText("参考答案", { exact: true })).toHaveCount(0);
  for (let i = 0; i < 5; i++) {
    const question = await openQuestion(page, i + 1);
    await question.getByLabel("题干上传图片", { exact: true }).setInputFiles(await pngFile(page, i + 1));
    await expect(question.locator(".asset-status").last()).toContainText("待上传");
    await finishQuestion(question);
  }
  let question = await openQuestion(page, 1);
  const originalStem = await question.getByRole("textbox", { name: "题干文字 1", exact: true }).inputValue();
  await question.getByRole("textbox", { name: "题干文字 1", exact: true }).fill(`取消这次卷内修改-${suffix}`);
  await cancelEdit(question);
  question = await openQuestion(page, 1);
  await expect(question.locator(".asset-status").last()).toContainText("待上传");
  const stem = question.getByRole("textbox", { name: "题干文字 1", exact: true });
  await expect(stem).toHaveValue(originalStem);
  const longStem = `只改卷内-${suffix}\n${"请观察实验记录，说明现象并写出你的判断。".repeat(9)}\n写出最后一步的依据。`;
  const explanation = "先比较实验记录。\n再根据题干条件说明理由。";
  await stem.fill(longStem);
  await question.getByRole("textbox", { name: "解题解析", exact: true }).fill(explanation);
  await question.getByRole("textbox", { name: "卷内题目分值", exact: true }).fill("0.29");
  await expect(question.getByRole("button", { name: "保存整卷", exact: true })).toHaveCount(0);
  await finishQuestion(question);
  const fullStem = firstCard.locator(".queue-question > .blocks-view .block-text");
  await expect(fullStem).toHaveText(longStem);
  await expect(fullStem).toHaveCSS("-webkit-line-clamp", "none");
  await expect(firstCard.getByRole("img", { name: "题目配图" })).toBeVisible();
  const picker = page.getByTestId("paper-picker");
  await picker.getByRole("button", { name: "再次加入", exact: true }).first().click();
  await confirm(page, "重复来源题");
  await expect(paperQuestionCount(picker, 6)).toBeVisible();
  await page.locator(".paper-queue-row").nth(5).getByRole("button", { name: "移至", exact: true }).click();
  await page.getByRole("textbox", { name: "移动目标题号", exact: true }).fill("1");
  await page.getByRole("button", { name: "移至指定题号", exact: true }).click();
  const id = await save(page), first = await read(page, id); expect(first.items).toHaveLength(6); expect(new Set(first.items.map((i: any) => i.paperItemId)).size).toBe(6); expect(first.fullScore).toBe(25.29);
  const explained = first.items.find((item: any) => item.content.stem[0].text === longStem);
  expect(explained.explanation).toBe(explanation);
  expect(new Set(first.items.map((i: any) => i.content.questionType)).size).toBe(5); expect(new Set(first.items.flatMap((i: any) => i.content.stem.filter((b: any) => b.type === "image").map((b: any) => b.mediaId))).size).toBe(5);
  const repeated = first.items.filter((i: any) => i.sourceQuestionId === first.items[0].sourceQuestionId); expect(repeated.length).toBe(2); expect(repeated[0].paperItemId).not.toBe(repeated[1].paperItemId);
  const bankNow = await page.request.get(`/api/v1/teacher/questions/${bank.find((q: any) => q.id === first.items.find((i: any) => i.content.stem[0].text.startsWith("只改卷内")).sourceQuestionId).id}`); expect((await bankNow.json()).content.stem).toHaveLength(1);
  const selectedId = new URL(page.url()).searchParams.get("itemId"); expect(first.items.map((i: any) => i.paperItemId)).toContain(selectedId);
  await editPaperInfo(page, "试卷说明", "第二次整卷保存");
  await save(page); const second = await read(page, id); expect(second.items.map((i: any) => i.paperItemId)).toEqual(first.items.map((i: any) => i.paperItemId));
  await page.reload();
  const info = await openPaperInfo(page);
  await expect(paperField(info, "试卷说明")).toHaveValue("第二次整卷保存");
  await cancelEdit(info);
  expect(new URL(page.url()).searchParams.get("itemId")).toBe(selectedId);
  question = await openQuestion(page, explained.order);
  await expect(question.getByRole("textbox", { name: "解题解析", exact: true })).toHaveValue(explanation);
  await cancelEdit(question);
  for (const [width, height] of [[1280, 720], [1440, 900], [1920, 1080]]) {
    await page.setViewportSize({ width: width!, height: height! }); expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    const directory = await picker.locator(".directory").boundingBox();
    const bankPane = await picker.locator(".bank-content").boundingBox();
    const paperPane = await queue.boundingBox();
    expect(directory && bankPane && paperPane && directory.x < bankPane.x && bankPane.x < paperPane.x).toBeTruthy();
    expect(directory!.width).toBeLessThan(150);
    expect(paperPane!.width).toBeGreaterThan(directory!.width + bankPane!.width);
    const button = await page.getByRole("button", { name: "保存整卷", exact: true }).boundingBox(); expect(button && button.y >= 0 && button.y + button.height <= height!).toBeTruthy(); await page.screenshot({ path: `test-results/live-paper-editor-${width}.png`, fullPage: true, animations: "disabled" });
  }
  await paperAction(page, "复制为新草稿"); await confirm(page, "复制试卷"); await expect(page).not.toHaveURL(new RegExp(`/papers/${id}/edit`)); const copied = await read(page, new URL(page.url()).pathname.split("/").at(-2)!);
  expect(copied.items).toHaveLength(6); expect(copied.items.every((item: any) => !second.items.some((old: any) => old.paperItemId === item.paperItemId))).toBe(true); expect(copied.items.map((item: any) => item.sourceQuestionId)).toEqual(second.items.map((item: any) => item.sourceQuestionId));
});

test("已有试卷加题后保存，提交和重读保持工作区、保存按钮和新题卡稳定", async ({ page }) => {
  await login(page);
  const subject = "英语";
  const [first, second] = await sources(page, subject, ["essay", "judge"]);
  await start(page, `保存保持位置-${suffix}`, subject);
  const picker = page.getByTestId("paper-picker");
  const queue = page.locator(".paper-queue-content");
  const saveButton = page.getByRole("button", { name: "保存整卷", exact: true });
  const add = (id: string) => picker.locator(`[data-question-id="${id}"]`).getByRole("button", { name: "加入卷末", exact: true }).click();

  await add(first.id);
  const question = await openQuestion(page, 1);
  const longStem = Array.from({ length: 40 }, (_, index) => `实验记录${index + 1}：比较两组观察现象并说明证据。`).join("\n");
  await question.getByRole("textbox", { name: "题干文字 1", exact: true }).fill(longStem);
  await finishQuestion(question);
  const firstCard = queue.locator(".paper-queue-row").first();
  await firstCard.evaluate((element) => element.setAttribute("data-save-regression-card", "first"));
  const pendingSecond = picker.locator(`[data-question-id="${second.id}"]`).getByRole("checkbox");
  await pendingSecond.press("Space");
  await expect(pendingSecond).toBeChecked();
  const id = await save(page);
  await expect(firstCard).toHaveAttribute("data-save-regression-card", "first");
  await expect(pendingSecond).toBeChecked();
  await add(second.id);
  await expect(paperQuestionCount(picker, 2)).toBeVisible();
  await expect(page).toHaveURL((url) => url.searchParams.get("itemId")?.startsWith("new-item-") ?? false);
  const newCard = queue.locator(".paper-queue-row").filter({ hasText: second.content.stem[0].text });
  await newCard.evaluate((element) => element.setAttribute("data-save-regression-card", "original"));
  await queue.evaluate((element) => { element.scrollTop = element.scrollHeight; });

  async function layout() {
    const workspace = await picker.boundingBox();
    const save = await saveButton.boundingBox();
    expect(workspace).not.toBeNull();
    expect(save).not.toBeNull();
    return {
      workspaceTop: workspace!.y,
      buttonX: save!.x,
      buttonY: save!.y,
      buttonWidth: save!.width,
      buttonHeight: save!.height,
      queueScroll: await queue.evaluate((element) => element.scrollTop),
      cardMarker: await newCard.getAttribute("data-save-regression-card"),
    };
  }
  const before = await layout();
  expect(before.queueScroll).toBeGreaterThan(0);
  const detailPath = `/api/v1/teacher/papers/${id}`;
  const matchesPaper = (url: URL) => url.pathname === detailPath;
  let releaseWrite!: () => void, releaseRead!: () => void;
  const holdWrite = new Promise<void>((resolve) => { releaseWrite = resolve; });
  const holdRead = new Promise<void>((resolve) => { releaseRead = resolve; });
  let writeCommitted = false, rereadHeld = false;
  const handler = async (route: Route) => {
    const method = route.request().method();
    if (method === "PUT") {
      await holdWrite;
      const response = await route.fetch();
      writeCommitted = response.ok();
      return route.fulfill({ response });
    }
    if (method === "GET" && writeCommitted && !rereadHeld) {
      rereadHeld = true;
      await holdRead;
    }
    return route.continue();
  };
  await page.route(matchesPaper, handler);
  const observations: Array<{ phase: string; position: Awaited<ReturnType<typeof layout>> }> = [];
  try {
    const writing = page.waitForRequest((request) => request.method() === "PUT" && matchesPaper(new URL(request.url())));
    await saveButton.click();
    await writing;
    await expect(saveButton).toBeDisabled();
    observations.push({ phase: "提交期间", position: await layout() });
    const written = page.waitForResponse((response) => response.request().method() === "PUT" && matchesPaper(new URL(response.url())));
    const rereading = page.waitForRequest((request) => request.method() === "GET" && writeCommitted && matchesPaper(new URL(request.url())));
    releaseWrite();
    expect((await written).status()).toBe(200);
    await rereading;
    await expect(saveButton).toBeDisabled();
    observations.push({ phase: "重读期间", position: await layout() });
    releaseRead();
    await expect(page.getByText("整卷已保存并重新读取。", { exact: true })).toBeVisible();
    await expect(saveButton).toBeEnabled();
    observations.push({ phase: "重读后", position: await layout() });
    const persisted = await read(page, id);
    expect(persisted.items.map((item: { sourceQuestionId: string }) => item.sourceQuestionId)).toEqual([first.id, second.id]);
    expect(new URL(page.url()).searchParams.get("itemId")).toBe(persisted.items[1].paperItemId);
  } finally {
    releaseWrite();
    releaseRead();
    await page.unroute(matchesPaper, handler);
  }
  for (const { phase, position } of observations) {
    for (const key of ["workspaceTop", "buttonX", "buttonY", "buttonWidth", "buttonHeight", "queueScroll"] as const) {
      expect.soft(Math.abs(position[key] - before[key]), `${phase} ${key}`).toBeLessThanOrEqual(1);
    }
    expect.soft(position.cardMarker, `${phase}仍使用原来的新题卡 DOM`).toBe(before.cardMarker);
  }
});

test("整卷预览等图和往返编排时保持版面与滚动位置", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await login(page);
  const subject = "生物";
  await sources(page, subject, ["essay", "judge"]);
  await start(page, `预览位置-${suffix}`, subject);
  await addAll(page, 2);

  const firstEdit = await openQuestion(page, 1);
  await firstEdit.getByLabel("题干上传图片", { exact: true }).setInputFiles(await pngFile(page));
  await expect(firstEdit.locator(".asset-status")).toContainText("待上传");
  await finishQuestion(firstEdit);
  const secondEdit = await openQuestion(page, 2);
  await secondEdit.getByRole("textbox", { name: "题干文字 1", exact: true }).fill(
    Array.from({ length: 36 }, (_, index) => `实验记录 ${index + 1}。比较观察结果并说明理由。`).join("\n"),
  );
  await finishQuestion(secondEdit);
  const saved = await read(page, await save(page));
  const mediaId = saved.items[0].content.stem.find((block: { type: string }) => block.type === "image")?.mediaId;
  expect(mediaId).toMatch(/^[0-9a-f-]+$/);

  const editor = page.locator(".paper-workspace");
  const editorImage = editor.locator(".paper-queue-row").first().getByRole("img", { name: "题目配图" });
  const decoded = (image: Locator) => image.evaluate((element: HTMLImageElement) => element.complete && element.naturalWidth > 0);
  await expect(editorImage).toBeVisible();
  await expect.poll(() => decoded(editorImage)).toBe(true);
  // Make the classic scrollbar width measurable even on platforms with overlay scrollbars.
  await page.addStyleTag({ content: "html::-webkit-scrollbar, .paper-preview-scroll::-webkit-scrollbar { width: 14px; }" });

  const bar = page.locator(".paper-bar");
  const preview = page.locator(".paper-preview-card");
  const viewport = preview.locator(".paper-preview-scroll");
  const firstFigure = preview.locator(".paper-preview-item").first().locator("figure");
  const secondQuestion = preview.locator(".paper-preview-item").nth(1);
  const previewImage = firstFigure.getByRole("img", { name: "题目配图" });
  async function box(locator: Locator) {
    const rect = await locator.boundingBox();
    expect(rect).not.toBeNull();
    return rect!;
  }
  function expectSameBox(actual: Awaited<ReturnType<typeof box>>, original: Awaited<ReturnType<typeof box>>, label: string) {
    for (const key of ["x", "y", "width", "height"] as const) {
      expect.soft(Math.abs(actual[key] - original[key]), `${label} ${key}`).toBeLessThanOrEqual(1);
    }
  }
  const editorBox = await box(editor);
  const barBox = await box(bar);

  let releaseMedia!: () => void;
  const holdMedia = new Promise<void>((resolve) => { releaseMedia = resolve; });
  let reads = 0;
  const matchingImage = (url: URL) => url.pathname === `/api/v1/media/${mediaId}/content`;
  const handler = async (route: Route) => {
    if (route.request().method() === "GET" && ++reads === 1) await holdMedia;
    await route.continue();
  };
  await page.route(matchingImage, handler);
  try {
    await page.getByRole("button", { name: "整卷预览", exact: true }).click();
    await expect(preview).toBeVisible();
    await expect(editor).toBeHidden();
    await expect.poll(() => reads).toBe(1);
    await expect(firstFigure.getByRole("status")).toHaveText("正在读取图片…");

    const pendingFigure = await box(firstFigure);
    const pendingSecond = await box(secondQuestion);
    expectSameBox(await box(bar), barBox, "图片读取时的卷头");
    expectSameBox(await box(preview), editorBox, "编排与预览外框");

    releaseMedia();
    await expect(previewImage).toBeVisible();
    await expect.poll(() => decoded(previewImage)).toBe(true);
    expectSameBox(await box(bar), barBox, "图片解码后的卷头");
    expectSameBox(await box(preview), editorBox, "图片解码后的预览外框");
    expectSameBox(await box(firstFigure), pendingFigure, "图片占位");
    expectSameBox(await box(secondQuestion), pendingSecond, "下一题");

    const imageUrl = await previewImage.getAttribute("src");
    await viewport.evaluate((element) => element.setAttribute("data-preview-regression", "original"));
    const scrollTop = await viewport.evaluate((element) => {
      element.scrollTop = 275;
      return element.scrollTop;
    });
    expect(scrollTop).toBeGreaterThan(0);
    await page.getByRole("button", { name: "返回编排", exact: true }).click();
    await expect(editor).toBeVisible();
    await expect(preview).toBeHidden();
    expectSameBox(await box(bar), barBox, "回到编排后的卷头");
    await page.getByRole("button", { name: "整卷预览", exact: true }).click();
    await expect(viewport).toBeVisible();
    await expect(viewport).toHaveAttribute("data-preview-regression", "original");
    await expect.poll(() => viewport.evaluate((element) => element.scrollTop)).toBe(scrollTop);
    await expect(previewImage).toHaveAttribute("src", imageUrl!);
    expect(reads).toBe(1);
  } finally {
    releaseMedia();
    await page.unroute(matchingImage, handler);
  }
});

test("跨知识目录保留待加入清单，单题与批量按卷末入卷并可确认重复", async ({ page }) => {
  await login(page);
  const subject = "地理";
  const fixture = await pickerSources(page, subject);
  await start(page, `目录选题-${suffix}`, subject);
  const picker = page.getByTestId("paper-picker");
  const directory = picker.getByRole("navigation", { name: "知识目录", exact: true });
  const browser = picker.getByTestId("question-bank-scroll");
  const navButton = (node: KnowledgeNode) => directory.getByRole("button", { name: node.name, exact: true });
  const row = (source: typeof fixture.a) => browser.locator(`[data-question-id="${source.id}"]`);
  const checkbox = (source: typeof fixture.a) => row(source).getByRole("checkbox", { name: `选择题目${source.stem}`, exact: true });
  async function expectInPaper(card: Locator, numbers: string) {
    const label = `已入卷 · 第 ${numbers} 题`;
    await expect(card).toHaveClass(/\bin-paper\b/);
    const badge = card.locator(".row-content").getByText(label, { exact: true });
    await expect(badge).toBeVisible();
    await expect(card.locator(".row-actions").getByText(label, { exact: true })).toHaveCount(0);
    expect(await badge.evaluate((element) => {
      const face = element.closest(".row-content")?.querySelector('[data-testid="bank-question-face"], .stem-preview');
      return !!face && !!(element.compareDocumentPosition(face) & Node.DOCUMENT_POSITION_FOLLOWING);
    })).toBe(true);
  }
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
  await expect(row(fixture.c)).not.toHaveClass(/\bin-paper\b/);
  await expect(row(fixture.draft)).toHaveCount(0);
  await expect(batchButton(picker, 2)).toBeEnabled();
  await cancelEdit(await openPaperInfo(page));
  await expect(page.locator(".paper-queue-row")).toHaveCount(0);

  await selectBranch(fixture.first);
  await expect(checkbox(fixture.a)).toBeChecked();
  await selectBranch(fixture.second);
  await expect(checkbox(fixture.b)).toBeChecked();
  await row(fixture.c).getByRole("button", { name: "加入卷末", exact: true }).click();
  await expect(paperQuestionCount(picker, 1)).toBeVisible();
  await expect(checkbox(fixture.b)).toBeChecked();
  await expectInPaper(row(fixture.c), "1");

  await picker.getByRole("button", { name: "查看清单", exact: true }).click();
  const waitingRows = picker.getByTestId("paper-picker-selection").getByRole("listitem");
  await expect(waitingRows).toHaveCount(2);
  await expect(waitingRows.nth(0)).toContainText(fixture.a.stem);
  await expect(waitingRows.nth(1)).toContainText(fixture.b.stem);
  await batchButton(picker, 2).click();
  await expect(paperQuestionCount(picker, 3)).toBeVisible();
  await expectInPaper(row(fixture.b), "3");

  await selectBranch(fixture.first);
  await expectInPaper(row(fixture.a), "2");
  await expect(checkbox(fixture.a)).toHaveCount(0);
  await row(fixture.a).getByRole("button", { name: "再次加入", exact: true }).click();
  const repeat = page.getByRole("dialog", { name: "重复来源题", exact: true });
  await repeat.getByRole("button", { name: "取消", exact: true }).click();
  await expect(paperQuestionCount(picker, 3)).toBeVisible();
  await row(fixture.a).getByRole("button", { name: "再次加入", exact: true }).click();
  await confirm(page, "重复来源题");
  await expect(paperQuestionCount(picker, 4)).toBeVisible();
  await expectInPaper(row(fixture.a), "2、4");
  const browseBackground = await row(fixture.a).evaluate((card) => getComputedStyle(card).backgroundColor);

  await picker.getByRole("combobox", { name: "搜索范围", exact: true }).selectOption("all");
  await picker.getByRole("textbox", { name: "题库关键词", exact: true }).fill(fixture.a.stem);
  await picker.getByRole("button", { name: "查询题目", exact: true }).click();
  const result = picker.getByTestId("question-bank-results").locator(`[data-question-id="${fixture.a.id}"]`);
  await expectInPaper(result, "2、4");
  await expect(result).toHaveCSS("background-color", browseBackground);
  await expect(result.getByRole("button", { name: "再次加入", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "第4题上移", exact: true }).click();
  await expectInPaper(result, "2、3");
  await page.getByRole("button", { name: "第3题下移", exact: true }).click();
  await expectInPaper(result, "2、4");

  await expect(page.locator(".paper-queue-row .queue-question > .blocks-view .block-text")).toHaveText([fixture.c.stem, fixture.a.stem, fixture.b.stem, fixture.a.stem]);
  const paper = await read(page, await save(page));
  expect(paper.items.map((item: { sourceQuestionId: string }) => item.sourceQuestionId)).toEqual([fixture.c.id, fixture.a.id, fixture.b.id, fixture.a.id]);
  expect(paper.items[1].paperItemId).not.toBe(paper.items[3].paperItemId);

  await page.getByRole("button", { name: "移除第4题", exact: true }).click();
  await confirm(page, "移除卷内题目");
  await expectInPaper(result, "2");
  await page.getByRole("button", { name: "移除第2题", exact: true }).click();
  await confirm(page, "移除卷内题目");
  await expect(result).not.toHaveClass(/\bin-paper\b/);
  await expect(result.getByText(/已入卷/)).toHaveCount(0);
  await expect(result.getByRole("button", { name: "加入卷末", exact: true })).toBeVisible();
});

test("试卷列表先填基本信息再组卷，暂存修改可以取消或应用", async ({ page }) => {
  await login(page);
  await page.goto("/live/teacher/papers?subject=不应预填");
  let creates = 0;
  page.on("request", (request) => { if (request.method() === "POST" && isList(new URL(request.url()))) creates++; });
  const create = page.getByRole("button", { name: "新建试卷", exact: true });
  const newPaper = page.getByRole("dialog", { name: "新建试卷", exact: true });
  await create.click();
  const subjectField = paperField(newPaper, "试卷学科");
  await expect(subjectField).toContainText("科学");
  await expect(subjectField).not.toContainText("不应预填");
  await paperField(newPaper, "试卷名称").fill("取消的试卷");
  await cancelEdit(newPaper);
  await expect(page).toHaveURL((url) => url.pathname === "/live/teacher/papers");
  expect(creates).toBe(0);

  await create.click();
  const title = `列表创建-${suffix}`, subject = "物理", description = "初始试卷说明";
  await expect(paperField(newPaper, "试卷名称")).toHaveValue("");
  await paperField(newPaper, "试卷名称").fill(title);
  await chooseSubject(paperField(newPaper, "试卷学科"), subject);
  await paperField(newPaper, "试卷说明").fill(description);
  await beginPaper(page, newPaper);
  await expect(page).toHaveURL((url) => url.pathname === "/live/teacher/papers/new");
  await expect(page.getByRole("heading", { name: title, exact: true })).toBeVisible();
  expect(creates).toBe(0);

  let info = await openPaperInfo(page);
  await expect(paperField(info, "试卷说明")).toHaveValue(description);
  await paperField(info, "试卷名称").fill("取消的名称");
  await cancelEdit(info);
  info = await openPaperInfo(page);
  await expect(paperField(info, "试卷名称")).toHaveValue(title);
  const revisedTitle = `列表创建已修改-${suffix}`;
  await paperField(info, "试卷名称").fill(revisedTitle);
  await applyPaperInfo(info);
  await expect(page.getByRole("heading", { name: revisedTitle, exact: true })).toBeVisible();
  expect(creates).toBe(0);
  expect(await read(page, await save(page))).toMatchObject({ title: revisedTitle, subject, description, items: [] });
  expect(creates).toBe(1);
});

test("组卷分隔线可拖动、键盘调整和恢复默认宽度，收起或堆叠时隐藏", async ({ page }) => {
  const desktop = { width: 1920, height: 1080 };
  await page.setViewportSize(desktop);
  await login(page);
  await start(page, `三栏宽度-${suffix}`, "科学");
  const picker = page.getByTestId("paper-picker");
  const directory = picker.locator(".directory");
  const bank = picker.locator(".bank-content");
  const paper = page.locator(".paper-queue");
  const directoryHandle = page.getByRole("separator", { name: "调整知识目录宽度", exact: true });
  const paperHandle = page.getByRole("separator", { name: "调整试卷宽度", exact: true });

  async function widths() {
    const boxes = await Promise.all([directory.boundingBox(), bank.boundingBox(), paper.boundingBox()]);
    expect(boxes.every(Boolean)).toBe(true);
    return { directory: boxes[0]!.width, bank: boxes[1]!.width, paper: boxes[2]!.width };
  }
  function expectStable(actual: number, previous: number) {
    expect(Math.abs(actual - previous)).toBeLessThanOrEqual(2);
  }
  async function drag(handle: Locator, dx: number) {
    await handle.click({ trial: true });
    const box = await handle.boundingBox();
    expect(box).not.toBeNull();
    const x = box!.x + box!.width / 2;
    const y = box!.y + box!.height / 2;
    expect(box!.y).toBeGreaterThan(8);
    await page.mouse.move(x, y);
    await page.mouse.down();
    // Leave the separator vertically before changing its width.
    await page.mouse.move(x, 8);
    await page.mouse.move(x + dx, 8, { steps: 5 });
    await page.mouse.up();
    return x + dx;
  }

  for (const handle of [directoryHandle, paperHandle]) {
    await expect(handle).toBeVisible();
    await expect(handle).toHaveAttribute("aria-orientation", "vertical");
    await handle.focus();
    await expect(handle).toBeFocused();
  }
  const defaults = await widths();
  expect(defaults.directory).toBeLessThan(150);
  expect(defaults.paper).toBeGreaterThan(defaults.directory + defaults.bank);

  const leftX = await drag(directoryHandle, 64);
  const left = await widths();
  expect(left.directory - defaults.directory).toBeGreaterThan(40);
  expectStable(defaults.bank - left.bank, left.directory - defaults.directory);
  expectStable(left.paper, defaults.paper);
  await page.mouse.move(leftX + 32, 8);
  expectStable((await widths()).directory, left.directory);

  await drag(paperHandle, 84);
  const right = await widths();
  expect(defaults.paper - right.paper).toBeGreaterThan(55);
  expectStable(right.bank - left.bank, defaults.paper - right.paper);
  expectStable(right.directory, left.directory);
  await paperHandle.press("ArrowLeft");
  const adjusted = await widths();
  expect(adjusted.paper).toBeGreaterThan(right.paper);
  expect(adjusted.bank).toBeLessThan(right.bank);
  expectStable(adjusted.directory, left.directory);

  await picker.getByRole("button", { name: "收起知识目录", exact: true }).click();
  await expect(directoryHandle).toBeHidden();
  await expect(paperHandle).toBeVisible();
  await picker.getByRole("button", { name: "展开知识目录", exact: true }).click();
  await expect(directoryHandle).toBeVisible();
  const expanded = await widths();
  expectStable(expanded.directory, adjusted.directory);
  expectStable(expanded.paper, adjusted.paper);

  await page.setViewportSize({ width: 700, height: desktop.height });
  await expect(directoryHandle).toBeHidden();
  await expect(paperHandle).toBeHidden();
  await page.setViewportSize(desktop);
  await expect(directoryHandle).toBeVisible();
  await expect(paperHandle).toBeVisible();
  await expect.poll(async () => {
    const restored = await widths();
    return Math.max(Math.abs(restored.directory - adjusted.directory), Math.abs(restored.paper - adjusted.paper));
  }).toBeLessThanOrEqual(2);

  await directoryHandle.dblclick();
  const resetDirectory = await widths();
  expectStable(resetDirectory.directory, defaults.directory);
  expectStable(resetDirectory.paper, adjusted.paper);
  await paperHandle.press("End");
  const widestPaper = await widths();
  expect(widestPaper.paper).toBeGreaterThan(defaults.paper);
  expect(widestPaper.bank).toBeGreaterThanOrEqual(199);
  expectStable(widestPaper.directory, defaults.directory);
  await paperHandle.press("ArrowLeft");
  expectStable((await widths()).paper, widestPaper.paper);
  await paperHandle.dblclick();
  const reset = await widths();
  expectStable(reset.directory, defaults.directory);
  expectStable(reset.bank, defaults.bank);
  expectStable(reset.paper, defaults.paper);
});

test("空草稿、整卷预览URL、复制新编号、归档不可恢复和删除不先保存", async ({ page }) => {
  await login(page); await start(page, `生命周期-${suffix}`, "化学"); const id = await save(page); expect((await read(page, id)).items).toHaveLength(0);
  await paperAction(page, "复制为新草稿"); await confirm(page, "复制试卷"); await expect(page).not.toHaveURL(new RegExp(`/papers/${id}/edit`)); const copyId = new URL(page.url()).pathname.split("/").at(-2)!; expect(copyId).not.toBe(id); expect((await read(page, copyId)).status).toBe("draft");
  await paperAction(page, "归档试卷"); await confirm(page, "归档试卷"); await expect(page.getByText("试卷已归档，不能恢复。如需修改，请复制为新草稿。", { exact: true })).toBeVisible(); await expect(page.getByRole("button", { name: "保存整卷", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "更多", exact: true }).click();
  await expect(page.getByRole("menuitem", { name: /恢复/ })).toHaveCount(0);
  await page.getByRole("menuitem", { name: "复制为新草稿", exact: true }).click(); await confirm(page, "复制试卷"); await expect(page.getByRole("button", { name: "保存整卷", exact: true })).toBeEnabled();
  let puts = 0; page.on("request", (r) => { if (r.method() === "PUT" && isDetail(new URL(r.url()))) puts++; }); await editPaperInfo(page, "试卷名称", "未保存的删除输入"); await paperAction(page, "删除草稿"); await confirm(page, "删除试卷草稿"); await expect(page).toHaveURL(/\/live\/teacher\/papers\?/); expect(puts).toBe(0);
  await page.goto(`/live/teacher/papers?keyword=${suffix}&status=all&pageSize=1&page=2`); await expect(page.getByRole("button", { name: "预览试卷", exact: true })).toHaveCount(1); let reads = 0; const count = (request: Request) => { if (request.method() === "GET" && isList(new URL(request.url()))) reads++; }; page.on("request", count);
  await page.getByRole("button", { name: "预览试卷", exact: true }).click(); await expect(page.getByRole("dialog", { name: "整卷预览", exact: true })).toBeVisible(); await page.reload(); await expect(page.getByRole("dialog", { name: "整卷预览", exact: true })).toBeVisible(); reads = 0; await page.getByRole("dialog", { name: "整卷预览", exact: true }).getByRole("button", { name: "关闭此对话框", exact: true }).click(); expect(reads).toBe(0); page.off("request", count);
});

test("批量读取失败不部分加入、换科取消保稿、确认清本地与离开三选", async ({ page }) => {
  await login(page); const subject = "信息科技"; const bank = await sources(page, subject, ["essay", "judge"]); await start(page, `批量保护-${suffix}`, subject);
  const picker = page.getByTestId("paper-picker");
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
  const id = await save(page);
  let info = await openPaperInfo(page);
  await chooseSubject(paperField(info, "试卷学科"), "数学");
  await info.getByRole("button", { name: "应用修改", exact: true }).click();
  const change = page.getByRole("dialog", { name: "更换试卷学科", exact: true });
  await cancelEdit(change);
  await expect(info).toBeVisible();
  await cancelEdit(info);
  await expect(page.locator(".paper-queue-row")).toHaveCount(2);
  info = await openPaperInfo(page);
  await expect(paperField(info, "试卷学科")).toContainText(subject);
  await chooseSubject(paperField(info, "试卷学科"), "数学");
  await info.getByRole("button", { name: "应用修改", exact: true }).click();
  await confirm(page, "更换试卷学科");
  await expect(info).toBeHidden();
  await expect(page.locator(".paper-queue-row")).toHaveCount(0);
  expect((await read(page, id)).items).toHaveLength(2);
  await page.getByRole("navigation", { name: "真实服务导航", exact: true }).getByRole("link", { name: "我的试卷", exact: true }).click();
  await page.getByRole("button", { name: "取消切换", exact: true }).click();
  info = await openPaperInfo(page);
  await expect(paperField(info, "试卷学科")).toContainText("数学");
  await cancelEdit(info);
  await page.getByRole("navigation", { name: "真实服务导航", exact: true }).getByRole("link", { name: "我的试卷", exact: true }).click(); await page.getByRole("button", { name: "保存后切换", exact: true }).click(); await expect(page).toHaveURL((url) => url.pathname === "/live/teacher/papers"); const updated = await read(page, id); expect(updated.subject).toBe("数学"); expect(updated.items).toHaveLength(0);
});

test("会话核验保稿与409旧基线，写成功读失败只重读，503整卷不重复写", async ({ page, context }) => {
  await login(page); await start(page, `恢复-${suffix}`, "科学"); const id = await save(page), original = await read(page, id); await editPaperInfo(page, "试卷名称", "本页草稿");
  const other = await context.newPage(); await other.goto(`/live/teacher/papers/${id}/edit`); await editPaperInfo(other, "试卷名称", "他窗新名称"); await save(other);
  const me = page.waitForResponse((r) => new URL(r.url()).pathname === "/api/v1/me"); await requestSessionCheck(page); await me; await expect(page.getByRole("heading", { name: "本页草稿", exact: true })).toBeVisible();
  const update = page.waitForRequest((r) => r.method() === "PUT" && isDetail(new URL(r.url()))); await page.getByRole("button", { name: "保存整卷", exact: true }).click(); expect((await update).postDataJSON().expectedUpdatedAt).toBe(original.updatedAt); await expect(page.getByText(/当前输入已保留/)).toBeVisible();
  const deletion = page.waitForRequest((r) => r.method() === "DELETE"); await paperAction(page, "删除草稿"); await confirm(page, "删除试卷草稿"); expect(new URL((await deletion).url()).searchParams.get("expectedUpdatedAt")).toBe(original.updatedAt); await expect(page.getByRole("heading", { name: "本页草稿", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "读取最新试卷", exact: true }).click(); await confirm(page, "读取最新试卷"); await expect(page.getByRole("heading", { name: "他窗新名称", exact: true })).toBeVisible(); await other.close();
  let writes = 0, failRead = true; page.on("request", (r) => { if (r.method() === "PUT" && isDetail(new URL(r.url()))) writes++; }); await page.route((url) => isDetail(url), async (route) => { if (route.request().method() === "GET" && failRead) { failRead = false; await route.fulfill({ status: 503, json: { error: { code: "DEPENDENCY_UNAVAILABLE", message: "read failed" } } }); } else await route.continue(); });
  await editPaperInfo(page, "试卷说明", "保存成功后重读故障"); await page.getByRole("button", { name: "保存整卷", exact: true }).click(); await expect(page.getByText(/整卷已保存，但重新读取失败/)).toBeVisible(); await expect(page.getByRole("button", { name: "保存整卷", exact: true })).toBeDisabled(); await page.getByRole("button", { name: "读取最新试卷", exact: true }).click(); await expect(page.getByRole("button", { name: "保存整卷", exact: true })).toBeEnabled(); expect(writes).toBe(1);
  await page.route((url) => isDetail(url), async (route) => { if (route.request().method() !== "PUT") return route.continue(); await route.fetch(); await route.fulfill({ status: 503, json: { error: { code: "DEPENDENCY_UNAVAILABLE", message: "commit unknown" } } }); });
  await editPaperInfo(page, "试卷说明", "503确实保存的内容"); await page.getByRole("button", { name: "保存整卷", exact: true }).click(); await expect(page.getByText(/整卷保存结果尚未确认/)).toBeVisible(); await expect(page.getByRole("button", { name: "保存整卷", exact: true })).toBeDisabled(); expect(writes).toBe(2); await page.getByRole("button", { name: "读取最新试卷", exact: true }).click(); await confirm(page, "读取最新试卷"); const recovered = await openPaperInfo(page);
  await expect(paperField(recovered, "试卷说明")).toHaveValue("503确实保存的内容");
  await cancelEdit(recovered); expect(writes).toBe(2);
});

test("guard新建保存后注销失败保正式ID，坏映射不重复新建且重读可恢复", async ({ page }) => {
  await login(page); await start(page, `退出与映射-${suffix}`, "科学"); let posts = 0, puts = 0; page.on("request", (r) => { if (r.method() === "POST" && isList(new URL(r.url()))) posts++; if (r.method() === "PUT" && isDetail(new URL(r.url()))) puts++; });
  await page.route("**/api/v1/auth/logout", (route) => route.abort("failed")); await page.getByRole("button", { name: "退出登录", exact: true }).click(); await page.getByRole("button", { name: "保存后切换", exact: true }).click(); await expect(page.getByText(/无法连接服务/).first()).toBeVisible(); await expect(page).toHaveURL(/\/papers\/[0-9a-f-]+\/edit/);
  await editPaperInfo(page, "试卷说明", "退出失败后继续编辑"); await save(page); expect(posts).toBe(1); expect(puts).toBe(1);
  const subject = "化学"; await sources(page, subject, ["essay"]); await start(page, `映射损坏-${suffix}`, subject); await addAll(page, 1);
  await page.route((url) => isList(url), async (route) => { if (route.request().method() !== "POST") return route.continue(); const response = await route.fetch(); const body = await response.json(); await route.fulfill({ response, json: { ...body, itemIdMap: [] } }); });
  await page.getByRole("button", { name: "保存整卷", exact: true }).click(); await expect(page.getByText(/整卷保存结果尚未确认/)).toBeVisible(); await expect(page.getByRole("heading", { name: `映射损坏-${suffix}`, exact: true })).toBeVisible(); await expect(page.getByRole("button", { name: "修改试卷信息", exact: true })).toBeDisabled(); await expect(page.getByRole("button", { name: "保存整卷", exact: true })).toBeDisabled(); expect(posts).toBe(2); await page.getByRole("button", { name: "读取最新试卷", exact: true }).click(); await confirm(page, "读取最新试卷"); await expect(page).toHaveURL(/\/papers\/[0-9a-f-]+\/edit/); await expect(page.getByRole("button", { name: "保存整卷", exact: true })).toBeEnabled(); expect(posts).toBe(2);
});

async function startAuto(page: Page, title: string, subject: string) {
  await page.goto("/live/teacher/papers/new?subject=不应预填");
  const dialog = page.getByRole("dialog", { name: "新建试卷", exact: true });
  await paperField(dialog, "试卷名称").fill(title);
  await chooseSubject(paperField(dialog, "试卷学科"), subject);
  await dialog.getByRole("button", { name: "自动组卷", exact: true }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByRole("dialog", { name: "自动组卷", exact: true })).toBeVisible();
}
async function waitAssemblyReady(page: Page) {
  const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  await expect(drawer.getByLabel("出题范围")).toHaveCount(0);
  await expect(drawer.locator(".assembly-scope-picker")).toHaveCount(0);
  await expect(drawer.locator(".lesson-scope-row").first()).toBeVisible({ timeout: 15_000 });
  await expect.poll(async () => {
    if (await drawer.getByRole("button", { name: "正在统计可用题目…", exact: true }).count()) return "";
    if (await drawer.getByText(/已选 \d/).count()) return "ready";
    if (await drawer.getByText("请先勾选出题范围。").count()) return "empty";
    return "";
  }, { timeout: 15_000 }).not.toBe("");
}
function unitHead(drawer: Locator, name: string) {
  return drawer.locator(".lesson-unit").filter({ has: drawer.page().locator(".lesson-unit-head h3", { hasText: name }) }).first().locator(".lesson-unit-head");
}
async function setCheckbox(box: Locator, checked: boolean) {
  const input = box.getByRole("checkbox");
  const indeterminate = await box.evaluate((element) => element.classList.contains("is-indeterminate") || !!element.querySelector(".is-indeterminate"));
  if (checked) {
    if (!(await input.isChecked())) await box.click();
    await expect(input).toBeChecked();
    return;
  }
  if (await input.isChecked() || indeterminate) await box.click();
  if (await input.isChecked() || await box.evaluate((element) => element.classList.contains("is-indeterminate") || !!element.querySelector(".is-indeterminate"))) await box.click();
  await expect(input).not.toBeChecked();
}
async function tickScopeLesson(page: Page, _lessonId: string, lessonName: string, checked: boolean) {
  const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  await waitAssemblyReady(page);
  const row = drawer.locator(".lesson-scope-row").filter({ hasText: lessonName }).first();
  await row.scrollIntoViewIfNeeded();
  await setCheckbox(row.locator(".el-checkbox"), checked);
}
async function tickScopeNode(page: Page, name: string, checked = true) {
  const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  await waitAssemblyReady(page);
  const unit = drawer.locator(".lesson-unit").filter({ has: drawer.page().locator(".lesson-unit-head h3", { hasText: name }) });
  if (await unit.count()) {
    await unitHead(drawer, name).scrollIntoViewIfNeeded();
    await setCheckbox(unitHead(drawer, name).locator(".el-checkbox"), checked);
    return;
  }
  await tickScopeLesson(page, "", name, checked);
}
async function uncheckAllUnits(page: Page) {
  const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  await waitAssemblyReady(page);
  const heads = drawer.locator(".lesson-unit-head");
  for (let index = 0; index < await heads.count(); index++) {
    await setCheckbox(heads.nth(index).locator(".el-checkbox"), false);
  }
}
async function keepOnlyUnit(page: Page, unitName: string) {
  const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  await waitAssemblyReady(page);
  const units = drawer.locator(".lesson-unit");
  for (let index = 0; index < await units.count(); index++) {
    const unit = units.nth(index);
    const title = (await unit.locator(".lesson-unit-head h3").innerText()).trim();
    await setCheckbox(unit.locator(".lesson-unit-head .el-checkbox"), title.includes(unitName));
  }
  await expect(drawer.getByText(/已选/)).toBeVisible({ timeout: 15_000 });
}

test("自动组卷设置页去掉出题范围后直接列出并按单元课时勾选", async ({ page }) => {
  test.setTimeout(180_000);
  await login(page);
  const fixture = await isolatedAssemblyScope(page, "科学", 2, 1);
  await startAuto(page, `自动组卷设置勾选-${suffix}`, "科学");
  const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  await waitAssemblyReady(page);
  await expect(drawer.getByLabel("出题范围")).toHaveCount(0);
  await expect(drawer.locator(".assembly-scope-picker")).toHaveCount(0);
  const countField = drawer.getByLabel("自动组卷题目数量");
  const scoreField = drawer.getByLabel("自动组卷每题分值");
  await expect(countField).toBeVisible();
  await expect(scoreField).toBeVisible();
  const countBox = await countField.boundingBox();
  const scoreBox = await scoreField.boundingBox();
  expect(countBox && scoreBox).toBeTruthy();
  expect(countBox!.x).toBeLessThan(scoreBox!.x);
  expect(Math.abs(countBox!.y - scoreBox!.y)).toBeLessThanOrEqual(8);
  const countControl = drawer.locator(".el-form-item").filter({ hasText: "题目数量" }).locator(".el-input-number");
  await expect(countControl.locator(".el-input-number__decrease")).toBeVisible();
  await expect(countControl.locator(".el-input-number__increase")).toBeVisible();
  await expect(scoreField).toHaveAttribute("type", "text");
  const firstLesson = drawer.locator(".lesson-scope-row").filter({ hasText: fixture.lessons[0]!.name }).first();
  const secondLesson = drawer.locator(".lesson-scope-row").filter({ hasText: fixture.lessons[1]!.name }).first();
  await expect(firstLesson).toBeVisible();
  await expect(secondLesson).toBeVisible();
  await expect(firstLesson.getByRole("checkbox")).toBeChecked();
  await expect(secondLesson.getByRole("checkbox")).toBeChecked();
  await expect(firstLesson.locator(".el-checkbox.is-indeterminate")).toHaveCount(0);
  const unit = unitHead(drawer, fixture.unit.name);
  await expect(unit.getByRole("checkbox")).toBeChecked();
  await tickScopeLesson(page, fixture.lessons[0]!.id, fixture.lessons[0]!.name, false);
  await expect(firstLesson).toBeVisible();
  await expect(firstLesson.getByRole("checkbox")).not.toBeChecked();
  await expect(firstLesson.locator(".el-checkbox.is-indeterminate")).toHaveCount(0);
  await expect(unit.locator(".el-checkbox")).toHaveAttribute("aria-checked", "mixed");
  await unit.locator(".el-checkbox").click();
  await expect(unit.getByRole("checkbox")).toBeChecked();
  await expect(firstLesson.getByRole("checkbox")).toBeChecked();
  await tickScopeLesson(page, fixture.lessons[0]!.id, fixture.lessons[0]!.name, false);
  await tickScopeLesson(page, fixture.lessons[0]!.id, fixture.lessons[0]!.name, true);
  await expect(firstLesson).toBeVisible();
  await expect(firstLesson.getByRole("checkbox")).toBeChecked();
  await tickScopeNode(page, fixture.unit.name, false);
  await expect(unit.getByRole("checkbox")).not.toBeChecked();
  await expect(firstLesson).toBeVisible();
  await expect(secondLesson).toBeVisible();
  await expect(firstLesson.getByRole("checkbox")).not.toBeChecked();
  await expect(secondLesson.getByRole("checkbox")).not.toBeChecked();
  await tickScopeNode(page, fixture.unit.name, true);
  await expect(unit.getByRole("checkbox")).toBeChecked();
  await expect(firstLesson.getByRole("checkbox")).toBeChecked();
});

test("自动组卷未勾选课时可以展开，改题数会勾选该课，单元只看课时勾选", async ({ page }) => {
  test.setTimeout(180_000);
  await login(page);
  const fixture = await isolatedAssemblyScope(page, "科学", 2, 1);
  await startAuto(page, `自动组卷展开未选课时-${suffix}`, "科学");
  const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  await waitAssemblyReady(page);
  const firstLesson = drawer.locator(".lesson-scope-row").filter({ hasText: fixture.lessons[0]!.name }).first();
  const secondLesson = drawer.locator(".lesson-scope-row").filter({ hasText: fixture.lessons[1]!.name }).first();
  const unit = unitHead(drawer, fixture.unit.name);
  await firstLesson.getByRole("button", { name: "展开" + fixture.lessons[0]!.name }).click();
  await expect(drawer.locator("#lesson-points-" + fixture.lessons[0]!.id)).toBeVisible();
  await tickScopeLesson(page, fixture.lessons[0]!.id, fixture.lessons[0]!.name, false);
  await expect(firstLesson.getByRole("checkbox")).not.toBeChecked();
  await expect(firstLesson.getByRole("button", { name: "收起" + fixture.lessons[0]!.name })).toBeVisible();
  const points = drawer.locator("#lesson-points-" + fixture.lessons[0]!.id + " .lesson-count-row");
  await expect(points).toHaveCount(1);
  await expect(points.first().getByLabel(fixture.points[0]!.name + "题数")).toHaveValue("0");
  await points.first().locator(".el-input-number__increase").click();
  await expect(firstLesson.getByRole("checkbox")).toBeChecked({ timeout: 15_000 });
  await expect(points.first().getByLabel(fixture.points[0]!.name + "题数")).not.toHaveValue("0");
  await expect(drawer.locator(".assembly-summary")).not.toContainText("含部分选中");
  await points.first().getByLabel(fixture.points[0]!.name + "题数").fill("0");
  await points.first().getByLabel(fixture.points[0]!.name + "题数").blur();
  await expect(firstLesson.getByRole("checkbox")).toBeChecked();
  await expect(points.first().getByLabel(fixture.points[0]!.name + "题数")).toHaveValue("0");
  await tickScopeLesson(page, fixture.lessons[0]!.id, fixture.lessons[0]!.name, false);
  await expect(firstLesson.getByRole("button", { name: "收起" + fixture.lessons[0]!.name })).toBeVisible();
  await expect(points.first().getByLabel(fixture.points[0]!.name + "题数")).toHaveValue("0");
  await tickScopeLesson(page, fixture.lessons[0]!.id, fixture.lessons[0]!.name, true);
  await expect(firstLesson.getByRole("checkbox")).toBeChecked({ timeout: 15_000 });
  await expect(points.first().getByLabel(fixture.points[0]!.name + "题数")).not.toHaveValue("0", { timeout: 15_000 });
  await tickScopeLesson(page, fixture.lessons[1]!.id, fixture.lessons[1]!.name, false);
  await expect(unit.locator(".el-checkbox")).toHaveAttribute("aria-checked", "mixed");
  await tickScopeLesson(page, fixture.lessons[1]!.id, fixture.lessons[1]!.name, true);
  await expect(unit.getByRole("checkbox")).toBeChecked();
  await expect(firstLesson.getByRole("checkbox")).toBeChecked();
  await expect(secondLesson.getByRole("checkbox")).toBeChecked();
});

test("自动组卷勾选范围、锁定后返回再抽、更换并加入保存", async ({ page }) => {
  test.setTimeout(180_000);
  await login(page);
  const fixture = await pickerSources(page, "科学");
  const authentication = await headers(page);
  for (const [index, point] of [fixture.first.point, fixture.first.point, fixture.second.point].entries()) {
    const created = await page.request.post("/api/v1/teacher/questions", {
      headers: authentication,
      data: {
        status: "active", defaultScore: 2,
        content: {
          questionType: "single", subject: "科学",
          stem: [{ type: "text", text: `自动组卷题${index}${suffix}` }],
          options: ["A", "B"].map((id) => ({ id, content: [{ type: "text", text: `选项${id}` }] })),
          blankCount: 0, referenceAnswer: "A", rubric: "按选项给分",
          knowledgePointIds: [point.id],
        },
      },
    });
    expect(created.status(), await created.text()).toBe(201);
  }
  await startAuto(page, `自动组卷-${suffix}`, "科学");
  const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  await waitAssemblyReady(page);
  await tickScopeNode(page, fixture.second.lesson.name, false);
  await expect(drawer.getByText(/已选/)).toBeVisible();
  await drawer.getByLabel("自动组卷题目数量").fill("2");
  await drawer.getByLabel("自动组卷题目数量").blur();
  await expect(drawer.getByRole("button", { name: "开始抽题", exact: true })).toBeEnabled({ timeout: 15_000 });
  await drawer.getByRole("button", { name: "开始抽题", exact: true }).click();
  await expect(drawer.getByRole("button", { name: "加入试卷", exact: true })).toBeVisible({ timeout: 15_000 });
  await expect(drawer.getByText("参考答案").first()).toBeVisible();
  const lock = drawer.getByRole("button", { name: /^锁定/ }).first();
  const lockedLabel = await lock.getAttribute("aria-label");
  await lock.click();
  await drawer.getByRole("button", { name: "返回设置", exact: true }).click();
  await expect(drawer.getByRole("button", { name: "开始抽题", exact: true })).toBeEnabled({ timeout: 15_000 });
  await drawer.getByRole("button", { name: "开始抽题", exact: true }).click();
  await expect(drawer.getByRole("button", { name: lockedLabel!.replace("锁定", "取消锁定"), exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(drawer.getByText("已锁定", { exact: true })).toHaveCount(0);
  const swap = drawer.getByRole("button", { name: /^更换/ }).first();
  if (await swap.isEnabled()) await swap.click();
  await drawer.getByRole("button", { name: "加入试卷", exact: true }).click();
  await expect(drawer).toBeHidden();
  await expect(page.locator(".paper-queue-row")).toHaveCount(2);
  await save(page);
});

async function isolatedAssemblyScope(page: Page, subject: string, lessonCount: number, questionsPerLesson: number) {
  const tag = randomBytes(3).toString("hex");
  const directory = await page.request.get("/api/v1/teacher/knowledge-nodes");
  expect(directory.status()).toBe(200);
  const { items } = await directory.json() as { items: KnowledgeNode[] };
  const book = items.find((item) => item.nodeType === "book" && item.subject === subject && item.status === "active");
  if (!book) throw new Error("自动组卷验收缺少本学科教材");
  const authentication = await headers(page);
  async function node(data: Record<string, unknown>): Promise<KnowledgeNode> {
    const response = await page.request.post("/api/v1/teacher/knowledge-nodes", { headers: authentication, data });
    expect(response.status(), await response.text()).toBe(201);
    return response.json();
  }
  const unit = await node({ nodeType: "unit", parentId: book.id, name: `组卷独立${suffix}${tag}`, sortOrder: 90 });
  const lessons = [];
  for (let index = 0; index < lessonCount; index++) {
    const lesson = await node({ nodeType: "lesson", parentId: unit.id, name: `组卷独立第${index + 1}课${suffix}${tag}`, sortOrder: index + 1 });
    const point = await node({
      nodeType: "point", parentId: lesson.id, name: `组卷独立点${index + 1}${suffix}${tag}`,
      contentScope: "project_extension", description: "独立临时数据库里的组卷验收。",
    });
    for (let q = 0; q < questionsPerLesson; q++) {
      const created = await page.request.post("/api/v1/teacher/questions", {
        headers: authentication,
        data: {
          status: "active", defaultScore: 2,
          content: {
            questionType: "essay", subject, stem: [{ type: "text", text: `isolated${index}-${q}${suffix}${tag}` }],
            options: [], blankCount: 0, referenceAnswer: "说明。", rubric: "", knowledgePointIds: [point.id],
          },
        },
      });
      expect(created.status(), await created.text()).toBe(201);
    }
    lessons.push({ lesson, point });
  }
  return { unit, lessons: lessons.map((item) => item.lesson), points: lessons.map((item) => item.point) };
}

async function expandAssemblyLessons(drawer: Locator, unitName?: string) {
  const root = unitName ? drawer.locator(".lesson-unit").filter({ hasText: unitName }) : drawer;
  for (let guard = 0; guard < 400; guard++) {
    const collapsed = root.locator('.lesson-expand[aria-expanded="false"]');
    if (await collapsed.count() === 0) return;
    const button = collapsed.first();
    await button.scrollIntoViewIfNeeded();
    await button.click();
  }
  throw new Error("自动组卷课时没有全部展开");
}

async function expectPlusInsideViewport(page: Page) {
  const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  await expandAssemblyLessons(drawer);
  const plus = drawer.locator(".lesson-count-row .el-input-number__increase").first();
  await expect(plus).toBeVisible();
  const box = await plus.boundingBox();
  const viewport = page.viewportSize();
  expect(box).toBeTruthy();
  expect(viewport).toBeTruthy();
  expect(box!.x).toBeGreaterThanOrEqual(0);
  expect(box!.x + box!.width).toBeLessThanOrEqual(viewport!.width + 0.5);
  const panel = await drawer.boundingBox();
  expect(panel).toBeTruthy();
  expect(panel!.x + panel!.width).toBeGreaterThanOrEqual(viewport!.width - 1);
}

test("自动组卷在范围统计未完成时不能抽题，完成后使用当前范围", async ({ page }) => {
  test.setTimeout(180_000);
  await login(page);
  const fixture = await pickerSources(page, "科学");
  await startAuto(page, `自动组卷延迟-${suffix}`, "科学");
  const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  await waitAssemblyReady(page);
  await page.route("**/api/v1/teacher/papers/auto-assembly/scope", async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 1200));
    await route.continue();
  });
  await tickScopeNode(page, fixture.first.lesson.name, false);
  await tickScopeNode(page, fixture.first.lesson.name, true);
  await tickScopeNode(page, fixture.second.lesson.name, false);
  await tickScopeNode(page, fixture.second.lesson.name, true);
  await expect(drawer.getByText(/已选/)).toBeVisible({ timeout: 15_000 });
  await expect(drawer.getByRole("button", { name: "开始抽题", exact: true })).toBeEnabled({ timeout: 15_000 });
  await expect(drawer.getByText(/可用 [1-9]\d* 道题/)).toBeVisible();
  await uncheckAllUnits(page);
  await tickScopeLesson(page, fixture.first.lesson.id, fixture.first.lesson.name, true);
  await tickScopeLesson(page, fixture.second.lesson.id, fixture.second.lesson.name, true);
  await expandAssemblyLessons(drawer);
  await expect(drawer.locator(".lesson-count-row").filter({ hasText: fixture.first.point.name })).toBeVisible();
  await expect(drawer.locator(".lesson-count-row").filter({ hasText: fixture.second.point.name })).toBeVisible();
  await drawer.getByLabel("自动组卷题目数量").fill("2");
  await drawer.getByLabel("自动组卷题目数量").blur();
  await expect(drawer.getByRole("button", { name: "开始抽题", exact: true })).toBeEnabled({ timeout: 15_000 });
  await drawer.getByRole("button", { name: "开始抽题", exact: true }).click();
  await expect(drawer.getByRole("button", { name: "加入试卷", exact: true })).toBeVisible({ timeout: 15_000 });
  await expect(drawer.locator(".preview-row").filter({ hasText: fixture.first.lesson.name }).first()).toBeVisible();
  await expect(drawer.locator(".preview-row").filter({ hasText: fixture.second.lesson.name }).first()).toBeVisible();
});

test("自动组卷范围统计失败后可重试，且不能按旧结果抽题", async ({ page }) => {
  test.setTimeout(180_000);
  await login(page);
  const fixture = await pickerSources(page, "科学");
  await startAuto(page, `自动组卷失败重试-${suffix}`, "科学");
  const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  await waitAssemblyReady(page);
  await expect(drawer.getByRole("button", { name: "开始抽题", exact: true })).toBeEnabled({ timeout: 15_000 });
  const listed = await drawer.locator(".lesson-scope-row").count();
  await page.route("**/api/v1/teacher/papers/auto-assembly/scope", async (route) => {
    await route.fulfill({ status: 500, json: { error: { code: "INTERNAL_ERROR", message: "scope failed" } } });
  });
  await tickScopeNode(page, fixture.second.lesson.name, false);
  await expect(drawer.getByRole("alert").filter({ hasText: "可用题数没有统计成功，请重试。" })).toBeVisible({ timeout: 15_000 });
  await expect(drawer.getByRole("button", { name: "重试", exact: true })).toBeVisible();
  await expect(drawer.getByRole("button", { name: "重试", exact: true })).toBeInViewport();
  await expect(drawer.locator(".draw-block-reason")).toHaveCount(0);
  await expect(drawer.getByRole("button", { name: "开始抽题", exact: true })).toBeDisabled();
  await expect(drawer.getByText(/已选/)).toHaveCount(0);
  await expect(drawer.locator(".lesson-scope-row")).toHaveCount(listed);
  await expect(drawer.locator(".lesson-scope-row").filter({ hasText: fixture.second.lesson.name })).toBeVisible();
  await page.unroute("**/api/v1/teacher/papers/auto-assembly/scope");
  await drawer.getByRole("button", { name: "重试", exact: true }).click();
  await expect(drawer.getByText(/已选/)).toBeVisible({ timeout: 15_000 });
  await expandAssemblyLessons(drawer);
  await expect(drawer.locator(".lesson-count-row").filter({ hasText: fixture.first.point.name })).toBeVisible();
  await expect(drawer.locator(".lesson-count-row").filter({ hasText: fixture.second.point.name })).toBeVisible();
  await expect(drawer.getByRole("button", { name: "开始抽题", exact: true })).toBeEnabled({ timeout: 15_000 });
});

test("自动组卷逐课勾选时题目数量随可用题恢复，加入更多范围后回到原来的总数", async ({ page }) => {
  test.setTimeout(180_000);
  await login(page);
  const first = await isolatedAssemblyScope(page, "科学", 3, 1);
  const second = await isolatedAssemblyScope(page, "科学", 1, 10);
  await startAuto(page, `自动组卷恢复总数-${suffix}`, "科学");
  const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  await uncheckAllUnits(page);
  await expect(drawer.getByLabel("自动组卷题目数量")).toHaveValue("0", { timeout: 15_000 });
  await expect(drawer.getByRole("button", { name: "题目数量自动合计" })).toBeVisible();
  await tickScopeNode(page, first.lessons[0]!.name, true);
  await expect(drawer.getByLabel("自动组卷题目数量")).toHaveValue("1", { timeout: 15_000 });
  await tickScopeNode(page, first.lessons[1]!.name, true);
  await expect(drawer.getByLabel("自动组卷题目数量")).toHaveValue("2", { timeout: 15_000 });
  await tickScopeNode(page, first.lessons[2]!.name, true);
  await expect(drawer.getByLabel("自动组卷题目数量")).toHaveValue("3", { timeout: 15_000 });
  await expect(drawer.locator(".lesson-scope-row").filter({ hasText: first.lessons[0]!.name })).toBeVisible();
  await expect(drawer.locator(".lesson-scope-row")).not.toHaveCount(0);
  await drawer.getByLabel("自动组卷题目数量").fill("10");
  await drawer.getByLabel("自动组卷题目数量").blur();
  await expect(drawer.getByRole("button", { name: "题目数量已定，点击改为自动合计" })).toBeVisible();
  await expect(drawer.getByLabel("自动组卷题目数量")).toHaveValue("3", { timeout: 15_000 });
  await expect(drawer.getByText("所选范围只有3道可用题，题目数量已调整为3。")).toBeVisible();
  await tickScopeNode(page, second.unit.name, true);
  await expect(drawer.getByLabel("自动组卷题目数量")).toHaveValue("10", { timeout: 15_000 });
  await expect(drawer.getByText(/题目数量已调整为/)).toHaveCount(0);
  await expect(drawer.getByRole("button", { name: "开始抽题", exact: true })).toBeEnabled({ timeout: 15_000 });
});

test("自动组卷逐个给知识点加题时保留其他知识点已填题数", async ({ page }) => {
  test.setTimeout(180_000);
  await login(page);
  const fixture = await isolatedAssemblyScope(page, "科学", 4, 3);
  await startAuto(page, `自动组卷逐个加题-${suffix}`, "科学");
  const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  await uncheckAllUnits(page);
  await expect(drawer.getByLabel("自动组卷题目数量")).toHaveValue("0", { timeout: 15_000 });
  for (const lesson of fixture.lessons) {
    const row = drawer.locator(".lesson-scope-row").filter({ hasText: lesson.name }).first();
    await row.getByRole("button", { name: "展开" + lesson.name }).click();
  }
  const pointRows = fixture.points.map((point) => drawer.locator(".lesson-count-row").filter({ hasText: point.name }).first());
  for (const row of pointRows) {
    await row.locator(".el-input-number__increase").click();
    await row.locator(".el-input-number__increase").click();
  }
  for (const [index, point] of fixture.points.entries()) {
    await expect(pointRows[index]!.getByLabel(point.name + "题数")).toHaveValue("2");
  }
  await expect(drawer.getByLabel("自动组卷题目数量")).toHaveValue("8");
  await expect(drawer.getByRole("button", { name: "题目数量自动合计" })).toBeVisible();
  await expect(drawer.getByRole("button", { name: "开始抽题", exact: true })).toBeEnabled({ timeout: 15_000 });
});

async function expectPointFixedTagSingleLine(drawer: Locator, pointName: string) {
  const row = drawer.locator(".lesson-count-row").filter({ hasText: pointName }).first();
  const tag = row.getByRole("button", { name: "取消" + pointName + "的已定", exact: true });
  const usable = row.locator(".point-usable");
  const stepper = row.locator(".el-input-number");
  await tag.scrollIntoViewIfNeeded();
  await expect(tag).toBeVisible();
  const tagBox = await tag.boundingBox();
  const usableBox = await usable.boundingBox();
  const stepperBox = await stepper.boundingBox();
  const rowBox = await row.boundingBox();
  expect(tagBox && usableBox && stepperBox && rowBox).toBeTruthy();
  expect(tagBox!.width).toBeGreaterThan(tagBox!.height);
  expect(tagBox!.height).toBeLessThanOrEqual(24);
  expect(Math.abs((tagBox!.y + tagBox!.height / 2) - (usableBox!.y + usableBox!.height / 2))).toBeLessThanOrEqual(4);
  expect(Math.abs((tagBox!.y + tagBox!.height / 2) - (stepperBox!.y + stepperBox!.height / 2))).toBeLessThanOrEqual(4);
  expect(tagBox!.x).toBeGreaterThanOrEqual(rowBox!.x - 0.5);
  expect(tagBox!.x + tagBox!.width).toBeLessThanOrEqual(rowBox!.x + rowBox!.width + 0.5);
  expect(await tag.evaluate((element) => getComputedStyle(element).whiteSpace)).toBe("nowrap");
  expect(await tag.evaluate((element) => getComputedStyle(element).flexShrink)).toBe("0");
}

test("自动组卷知识点已定标记在宽窄抽屉里都单行显示", async ({ page }) => {
  test.setTimeout(180_000);
  await login(page);
  const fixture = await isolatedAssemblyScope(page, "科学", 2, 3);
  const longName = "简易放大镜的设计与检验";
  const authentication = await headers(page);
  const current = await page.request.get(`/api/v1/teacher/knowledge-nodes/${fixture.points[0]!.id}`);
  expect(current.status()).toBe(200);
  const point = await current.json() as KnowledgeNode & { updatedAt: string; description?: string; boundary?: string; sourceRefs?: unknown; contentScope?: string; sortOrder?: number; status?: string };
  const renamed = await page.request.patch(`/api/v1/teacher/knowledge-nodes/${fixture.points[0]!.id}`, {
    headers: authentication,
    data: {
      name: longName,
      status: point.status,
      sortOrder: point.sortOrder,
      description: point.description,
      boundary: point.boundary,
      sourceRefs: point.sourceRefs,
      contentScope: point.contentScope,
      expectedUpdatedAt: point.updatedAt,
    },
  });
  expect(renamed.status(), await renamed.text()).toBe(200);
  await startAuto(page, `自动组卷已定单行-${suffix}`, "科学");
  const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  await keepOnlyUnit(page, fixture.unit.name);
  await expandAssemblyLessons(drawer, fixture.unit.name);
  const names = [longName, fixture.points[1]!.name];
  for (const name of names) {
    const row = drawer.locator(".lesson-count-row").filter({ hasText: name }).first();
    await row.locator(".el-input-number__increase").click();
    await expect(row.getByRole("button", { name: "取消" + name + "的已定", exact: true })).toBeVisible();
  }
  await expect(drawer.getByRole("button", { name: "题目数量自动合计" })).toBeVisible();
  const pointTag = drawer.getByRole("button", { name: "取消" + longName + "的已定", exact: true });
  await pointTag.hover();
  await expect(page.getByRole("tooltip", { name: "点击取消已定，改回自动分配" })).toBeVisible();
  expect(await pointTag.evaluate((element) => getComputedStyle(element).cursor)).toBe("pointer");
  await drawer.getByRole("button", { name: "题目数量自动合计" }).hover();
  await expect(page.getByRole("tooltip", { name: "题数等于各知识点之和，修改题目数量后变为已定" })).toBeVisible();
  await drawer.getByRole("button", { name: "全部重新分配", exact: true }).hover();
  await expect(page.getByRole("tooltip", { name: "清除所有知识点的已定，按当前题目数量重新分配" })).toBeVisible();
  const total = drawer.getByLabel("自动组卷题目数量");
  await total.fill("2");
  await total.blur();
  await expect(drawer.getByRole("button", { name: "题目数量已定，点击改为自动合计" })).toBeVisible();
  await drawer.getByRole("button", { name: "题目数量已定，点击改为自动合计" }).hover();
  await expect(page.getByRole("tooltip", { name: "点击改回自动合计" })).toBeVisible();
  await drawer.getByRole("button", { name: "题目数量已定，点击改为自动合计" }).click();
  await expect(drawer.getByRole("button", { name: "题目数量自动合计" })).toBeVisible();
  for (const size of [{ width: 1280, height: 800 }, { width: 1024, height: 768 }]) {
    await page.setViewportSize(size);
    await expect(drawer.locator(".lesson-count-row").filter({ hasText: longName })).toBeVisible();
    for (const name of names) await expectPointFixedTagSingleLine(drawer, name);
    const totalTag = drawer.getByRole("button", { name: "题目数量自动合计" });
    const totalBox = await totalTag.boundingBox();
    const pointBox = await drawer.getByRole("button", { name: "取消" + longName + "的已定", exact: true }).boundingBox();
    expect(totalBox && pointBox).toBeTruthy();
    expect(pointBox!.height).toBeLessThanOrEqual(totalBox!.height + 2);
  }
});

test("自动组卷抽屉打开时页面不跟着滚动", async ({ page }) => {
  test.setTimeout(180_000);
  await page.setViewportSize({ width: 1440, height: 520 });
  await login(page);
  const fixture = await isolatedAssemblyScope(page, "科学", 8, 2);
  await startAuto(page, `自动组卷滚动-${suffix}`, "科学");
  const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  await page.evaluate(() => { document.body.style.minHeight = "2400px"; window.scrollTo(0, 0); });
  const shortBefore = await page.evaluate(() => window.scrollY);
  await drawer.hover();
  await page.mouse.wheel(0, 500);
  expect(await page.evaluate(() => window.scrollY)).toBe(shortBefore);
  await page.locator(".assembly-drawer-overlay").hover({ position: { x: 20, y: 80 } });
  await page.mouse.wheel(0, 500);
  expect(await page.evaluate(() => window.scrollY)).toBe(shortBefore);
  await keepOnlyUnit(page, fixture.unit.name);
  await expect(drawer.locator(".lesson-unit").filter({ hasText: fixture.unit.name }).locator(".lesson-scope-row")).toHaveCount(8, { timeout: 15_000 });
  expect(await page.evaluate(() => window.scrollY)).toBe(shortBefore);
  await drawer.locator(".lesson-scope-row").first().scrollIntoViewIfNeeded();
  expect(await page.evaluate(() => window.scrollY)).toBe(shortBefore);
  const body = drawer.locator(".el-drawer__body");
  await body.hover();
  const drawerBefore = await body.evaluate((element) => element.scrollTop);
  await page.mouse.wheel(0, 400);
  await expect.poll(() => body.evaluate((element) => element.scrollTop)).toBeGreaterThan(drawerBefore);
  expect(await page.evaluate(() => window.scrollY)).toBe(shortBefore);
  await body.evaluate((element) => { element.scrollTop = element.scrollHeight; });
  await page.mouse.wheel(0, 400);
  expect(await page.evaluate(() => window.scrollY)).toBe(shortBefore);
  await page.setViewportSize({ width: 390, height: 520 });
  await page.evaluate(() => window.scrollTo(0, 0));
  await drawer.hover();
  await page.mouse.wheel(0, 500);
  expect(await page.evaluate(() => window.scrollY)).toBe(0);
  const panel = await drawer.boundingBox();
  expect(panel).toBeTruthy();
  expect(panel!.x + panel!.width).toBeGreaterThanOrEqual(389);
});

async function stickyTops(page: Page) {
  return page.evaluate(() => ({
    topbar: document.querySelector(".live-topbar")!.getBoundingClientRect().top,
    paperBar: document.querySelector(".paper-bar")!.getBoundingClientRect().top,
    queueRow: document.querySelector(".paper-queue-row")!.getBoundingClientRect().top,
    scrollY: window.scrollY,
  }));
}

test("自动组卷打开时粘性顶栏和试卷内容保持原位", async ({ page }) => {
  test.setTimeout(180_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await login(page);
  await sources(page, "科学");
  await start(page, `自动组卷粘顶-${suffix}`, "科学");
  const picker = page.getByTestId("paper-picker");
  const addButtons = picker.getByRole("button", { name: "加入卷末", exact: true });
  await expect(addButtons.first()).toBeVisible();
  let listed = 0;
  await expect.poll(async () => {
    const next = await addButtons.count();
    const stable = next > 0 && next === listed;
    listed = next;
    return stable;
  }).toBe(true);
  await addAll(page, listed);
  await page.evaluate(() => { document.body.style.minHeight = "2400px"; window.scrollTo(0, 600); });
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(600);
  const before = await stickyTops(page);
  expect(before.scrollY).toBe(600);
  const fixture = await pickerSources(page, "科学");
  await page.getByRole("button", { name: "自动组卷", exact: true }).click();
  const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  await expect(drawer).toBeVisible();
  const opened = await stickyTops(page);
  expect(opened).toEqual(before);
  await waitAssemblyReady(page);
  await tickScopeNode(page, fixture.second.lesson.name, false);
  await tickScopeNode(page, fixture.second.lesson.name, true);
  await expect(drawer.locator(".lesson-scope-row").first()).toBeVisible({ timeout: 15_000 });
  const ticked = await stickyTops(page);
  expect(ticked).toEqual(before);
  await drawer.getByRole("button", { name: "关闭此对话框", exact: true }).click();
  await expect(drawer).toBeHidden();
  const closed = await stickyTops(page);
  expect(closed).toEqual(before);
});

test("手机设置里取消一课后第一行课时位置不变", async ({ page }) => {
  test.setTimeout(180_000);
  await login(page);
  await page.setViewportSize({ width: 390, height: 844 });
  const fixture = await isolatedAssemblyScope(page, "科学", 28, 1);
  await startAuto(page, `自动组卷摘要-${suffix}`, "科学");
  const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  await keepOnlyUnit(page, fixture.unit.name);
  const unitRows = drawer.locator(".lesson-unit").filter({ hasText: fixture.unit.name }).locator(".lesson-scope-row");
  await expect(unitRows).toHaveCount(28, { timeout: 15_000 });
  const listed = await drawer.locator(".lesson-scope-row").count();
  const summary = drawer.locator(".assembly-summary");
  await expect(summary).toBeVisible();
  const first = drawer.locator(".lesson-scope-row").filter({ hasText: fixture.lessons[0]!.name }).first();
  const firstName = fixture.lessons[0]!.name;
  await expect(first).toContainText(firstName);
  const body = drawer.locator(".el-drawer__body");
  const scrollBefore = await body.evaluate((element) => element.scrollTop);
  const before = (await first.boundingBox())!.y;
  const later = fixture.lessons[fixture.lessons.length - 1]!;
  await tickScopeLesson(page, later.id, later.name, false);
  await body.evaluate((element, top) => { element.scrollTop = top; }, scrollBefore);
  await expect(drawer.locator(".lesson-scope-row")).toHaveCount(listed, { timeout: 15_000 });
  await expect(unitRows).toHaveCount(28);
  await expect(drawer.locator(".lesson-scope-row").filter({ hasText: later.name }).getByRole("checkbox")).not.toBeChecked();
  await expect(summary).toContainText("含部分选中");
  await expect(first).toContainText(firstName);
  const unticked = (await first.boundingBox())!.y;
  expect(Math.abs(unticked - before)).toBeLessThanOrEqual(1);
  await tickScopeLesson(page, later.id, later.name, true);
  await body.evaluate((element, top) => { element.scrollTop = top; }, scrollBefore);
  await expect(drawer.locator(".lesson-scope-row")).toHaveCount(listed, { timeout: 15_000 });
  await expect(drawer.locator(".lesson-scope-row").filter({ hasText: later.name }).getByRole("checkbox")).toBeChecked();
  await expect(first).toContainText(firstName);
  const reticked = (await first.boundingBox())!.y;
  expect(Math.abs(reticked - before)).toBeLessThanOrEqual(1);
});

async function closeAndReopenAssembly(page: Page) {
  const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  await drawer.getByRole("button", { name: "关闭此对话框", exact: true }).click();
  await expect(drawer).toBeHidden();
  await page.getByRole("button", { name: "自动组卷", exact: true }).click();
  await expect(page.getByRole("dialog", { name: "自动组卷", exact: true })).toBeVisible();
}

test("自动组卷关闭再打开后会重新统计并可直接抽题", async ({ page }) => {
  test.setTimeout(180_000);
  await login(page);
  const fixture = await isolatedAssemblyScope(page, "科学", 2, 2);
  for (const size of [{ width: 1440, height: 900 }, { width: 390, height: 844 }]) {
    await page.setViewportSize(size);
    await startAuto(page, `自动组卷重开-${size.width}-${suffix}`, "科学");
    const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
    await keepOnlyUnit(page, fixture.unit.name);
    await expect(drawer.locator(".lesson-unit").filter({ hasText: fixture.unit.name }).locator(".lesson-scope-row")).toHaveCount(2, { timeout: 15_000 });
    const listed = await drawer.locator(".lesson-scope-row").count();
    await expect(drawer.getByRole("button", { name: "开始抽题", exact: true })).toBeEnabled({ timeout: 15_000 });
    await closeAndReopenAssembly(page);
    const reopened = page.getByRole("dialog", { name: "自动组卷", exact: true });
    await expect(reopened.getByText(/已选/)).toBeVisible({ timeout: 15_000 });
    await expect(reopened.locator(".lesson-scope-row")).toHaveCount(listed);
    await expect(reopened.getByText("正在统计可用题目…")).toHaveCount(0);
    await expect(reopened.getByRole("button", { name: "开始抽题", exact: true })).toBeEnabled({ timeout: 15_000 });
    await reopened.getByRole("button", { name: "开始抽题", exact: true }).click();
    await expect(reopened.getByRole("button", { name: "加入试卷", exact: true })).toBeVisible({ timeout: 15_000 });
  }
});

test("手机宽度下出题范围目录可以滚动到后面的单元并勾选", async ({ page }) => {
  test.setTimeout(180_000);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/live/login");
  await page.getByLabel("账号", { exact: true }).fill(teacher.login!);
  await page.getByLabel("密码", { exact: true }).fill(teacher.password!);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page.getByRole("button", { name: "退出登录", exact: true })).toBeVisible();
  const authentication = await headers(page);
  const directory = await page.request.get("/api/v1/teacher/knowledge-nodes");
  expect(directory.status()).toBe(200);
  const { items } = await directory.json() as { items: KnowledgeNode[] };
  const book = items.find((item) => item.nodeType === "book" && item.subject === "科学" && item.name === "五年级上册" && item.status === "active");
  if (!book) throw new Error("自动组卷验收缺少五年级上册");
  async function node(data: Record<string, unknown>): Promise<KnowledgeNode> {
    const response = await page.request.post("/api/v1/teacher/knowledge-nodes", { headers: authentication, data });
    expect(response.status(), await response.text()).toBe(201);
    return response.json();
  }
  const tag = randomBytes(3).toString("hex");
  const units = [];
  for (const [index, name] of ["微小世界", "工具与技术", "运动和力", "地球表面的变化"].entries()) {
    const unit = await node({ nodeType: "unit", parentId: book.id, name: `${name}${suffix}${tag}`, sortOrder: 40 + index });
    for (let lessonIndex = 0; lessonIndex < 3; lessonIndex++) {
      await node({ nodeType: "lesson", parentId: unit.id, name: `第${lessonIndex + 1}课${name}${suffix}${tag}`, sortOrder: lessonIndex + 1 });
    }
    units.push(unit);
  }
  const laterBook = await node({ nodeType: "book", parentId: null, name: `六年级上册${suffix}${tag}`, subject: "科学", publisher: "验证出版社", edition: "验证版", gradeLevel: 6, volume: "上册", sortOrder: 80 });
  await node({ nodeType: "unit", parentId: laterBook.id, name: `六年级单元${suffix}${tag}`, sortOrder: 1 });
  await startAuto(page, `自动组卷目录滚动-${suffix}`, "科学");
  const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  await waitAssemblyReady(page);
  await page.evaluate(() => { document.body.style.minHeight = "2000px"; window.scrollTo(0, 0); });
  await expect(drawer.getByLabel("出题范围")).toHaveCount(0);
  const target = units[units.length - 1]!;
  const targetHead = unitHead(drawer, target.name);
  const body = drawer.locator(".el-drawer__body");
  await body.hover();
  for (let step = 0; step < 16; step++) {
    const box = await targetHead.boundingBox();
    const viewport = page.viewportSize();
    if (box && viewport && box.y >= 0 && box.y + box.height <= viewport.height) break;
    await page.mouse.wheel(0, 240);
  }
  await expect(targetHead).toBeInViewport();
  const pageBefore = await page.evaluate(() => window.scrollY);
  await setCheckbox(targetHead.locator(".el-checkbox"), false);
  await expect(targetHead.getByRole("checkbox")).not.toBeChecked();
  await expect(drawer.locator(".lesson-unit").filter({ hasText: target.name }).locator(".lesson-scope-row").first()).toBeVisible();
  await expect(drawer.locator(".lesson-unit").filter({ hasText: target.name }).locator(".lesson-scope-row").first().getByRole("checkbox")).not.toBeChecked();
  expect(await page.evaluate(() => window.scrollY)).toBe(pageBefore);
  await body.evaluate((element) => { element.scrollTop = element.scrollHeight; });
  await page.mouse.wheel(0, 400);
  expect(await page.evaluate(() => window.scrollY)).toBe(pageBefore);
});

async function assemblyNoticeBoxes(drawer: Locator) {
  return drawer.locator(".el-alert").evaluateAll((nodes) => nodes.map((node) => ({
    text: (node.textContent || "").trim(),
    scrollHeight: node.scrollHeight,
    clientHeight: node.clientHeight,
  })));
}

async function expectAssemblyNoticesUnclipped(drawer: Locator) {
  const notices = await assemblyNoticeBoxes(drawer);
  expect(notices.length).toBeGreaterThan(0);
  for (const notice of notices) {
    expect(notice.scrollHeight, notice.text).toBeLessThanOrEqual(notice.clientHeight);
  }
}

async function expectNoticeInFooterViewport(page: Page, drawer: Locator, text: RegExp) {
  const body = drawer.locator(".el-drawer__body");
  await body.evaluate((element) => { element.scrollTop = 0; });
  await drawer.getByText("自动组卷", { exact: true }).click();
    await expect(page.getByLabel("出题范围")).toHaveCount(0);
  const notice = drawer.locator(".el-drawer__footer").getByText(text);
  await expect(notice).toBeVisible();
  await expect(notice).toBeInViewport();
  const box = await notice.boundingBox();
  const viewport = page.viewportSize();
  expect(box).toBeTruthy();
  expect(viewport).toBeTruthy();
  expect(box!.y).toBeGreaterThanOrEqual(0);
  expect(box!.y + box!.height).toBeLessThanOrEqual(viewport!.height + 1);
  await expectAssemblyNoticesUnclipped(drawer);
}

async function expectLastLessonAboveFooter(drawer: Locator) {
  const body = drawer.locator(".el-drawer__body");
  await body.evaluate((element) => { element.scrollTop = element.scrollHeight; });
  const last = drawer.locator(".lesson-scope-row, .lesson-count-row").last();
  const footer = drawer.locator(".el-drawer__footer");
  const lastBox = await last.boundingBox();
  const footerBox = await footer.boundingBox();
  expect(lastBox).toBeTruthy();
  expect(footerBox).toBeTruthy();
  expect(lastBox!.y + lastBox!.height).toBeLessThanOrEqual(footerBox!.y + 1);
}

test("自动组卷点击加减时保留课时行，提示完整且按钮位置不变", async ({ page }) => {
  test.setTimeout(240_000);
  await login(page);
  const fixture = await isolatedAssemblyScope(page, "科学", 28, 2);
  await startAuto(page, `自动组卷稳定点击-${suffix}`, "科学");
  const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  await keepOnlyUnit(page, fixture.unit.name);
  await expect(drawer.locator(".lesson-unit").filter({ hasText: fixture.unit.name }).locator(".lesson-scope-row")).toHaveCount(28, { timeout: 15_000 });
  await expandAssemblyLessons(drawer, fixture.unit.name);
  await expect(drawer.locator(".lesson-unit").filter({ hasText: fixture.unit.name }).locator(".lesson-count-row")).toHaveCount(28, { timeout: 15_000 });
  const total = drawer.getByLabel("自动组卷题目数量");
  await total.fill("14");
  await total.blur();
  await expect(drawer.getByText(/至少需要28道/)).toBeVisible({ timeout: 15_000 });
  await expect(drawer.getByRole("button", { name: "开始抽题", exact: true })).toBeEnabled({ timeout: 15_000 });

  async function markRows() {
    await drawer.locator(".lesson-count-row").evaluateAll((nodes) => {
      (window as unknown as { __assemblyRows?: Element[] }).__assemblyRows = nodes;
    });
  }
  async function expectSameRows() {
    expect(await drawer.locator(".lesson-count-row").count()).toBe(28);
    expect(await page.evaluate(() => {
      const before = (window as unknown as { __assemblyRows?: Element[] }).__assemblyRows ?? [];
      const now = [...document.querySelectorAll(".assembly-drawer-panel .lesson-count-row")];
      return before.length === 28 && now.length === 28 && now.every((node, index) => node === before[index]);
    })).toBe(true);
  }
  let inflight = 0;
  async function waitForScopeIdle() {
    await page.waitForTimeout(320);
    await expect.poll(() => inflight, { timeout: 15_000 }).toBe(0);
    await expect(drawer.getByText(/已选/)).toBeVisible({ timeout: 15_000 });
    await expect(drawer.locator(".lesson-count-row")).toHaveCount(28);
  }
  async function clickAndHold(button: Locator) {
    await button.scrollIntoViewIfNeeded();
    const before = await button.boundingBox();
    expect(before).toBeTruthy();
    await markRows();
    await button.click();
    await expect(drawer.locator(".lesson-count-row")).toHaveCount(28);
    await expect(drawer.getByText(/已选/)).toBeVisible();
    await expect(drawer.getByText("正在统计可用题目…")).toHaveCount(0);
    await expect(drawer.getByRole("button", { name: "开始抽题", exact: true })).toHaveText("开始抽题");
    await expectSameRows();
    const during = await button.boundingBox();
    expect(during).toBeTruthy();
    expect(Math.abs(during!.x - before!.x)).toBeLessThanOrEqual(1);
    expect(Math.abs(during!.y - before!.y)).toBeLessThanOrEqual(1);
    await waitForScopeIdle();
    await expectSameRows();
    const after = await button.boundingBox();
    expect(after).toBeTruthy();
    expect(Math.abs(after!.x - before!.x)).toBeLessThanOrEqual(1);
    expect(Math.abs(after!.y - before!.y)).toBeLessThanOrEqual(1);
  }

  for (const size of [{ width: 1280, height: 700 }, { width: 1440, height: 900 }, { width: 390, height: 844 }, { width: 375, height: 667 }]) {
    await page.setViewportSize(size);
    await expect(drawer.locator(".lesson-count-row")).toHaveCount(28);
    await expectNoticeInFooterViewport(page, drawer, /至少需要28道/);
    await expect(drawer.getByLabel("出题范围")).toHaveCount(0);
    await expect(drawer.getByLabel("自动组卷题目数量")).toBeVisible();
    await expect(drawer.getByLabel("自动组卷每题分值")).toBeVisible();
    await expectLastLessonAboveFooter(drawer);
    const footerBox = await drawer.locator(".el-drawer__footer").boundingBox();
    expect(footerBox).toBeTruthy();
    if (size.width <= 390) expect(footerBox!.height).toBeLessThanOrEqual(size.height * 0.34);
  }

  const totalPlus = drawer.locator(".el-form-item").filter({ hasText: "题目数量" }).locator(".el-input-number__increase");
  const totalMinus = drawer.locator(".el-form-item").filter({ hasText: "题目数量" }).locator(".el-input-number__decrease");
  const lessonPlus = drawer.locator(".lesson-count-row .el-input-number__increase").first();
  for (const size of [{ width: 1280, height: 700 }, { width: 1440, height: 900 }, { width: 390, height: 844 }]) {
    await page.setViewportSize(size);
    await total.fill("14");
    await total.blur();
    await expect(total).toHaveValue("14", { timeout: 15_000 });
    await expect(drawer.getByText(/至少需要28道/)).toBeVisible({ timeout: 15_000 });
    await page.route("**/api/v1/teacher/papers/auto-assembly/scope", async (route) => {
      inflight += 1;
      try {
        await new Promise((resolve) => setTimeout(resolve, 400));
        await route.continue();
      } catch {
        // The page may close or replace the route while a delayed count is in flight.
      } finally {
        inflight -= 1;
      }
    });
    const body = drawer.locator(".el-drawer__body");
    await total.scrollIntoViewIfNeeded();
    const scrollBefore = await body.evaluate((element) => element.scrollTop);
    await clickAndHold(totalPlus);
    expect(await body.evaluate((element) => element.scrollTop)).toBe(scrollBefore);
    await expect(total).toHaveValue("15");
    await clickAndHold(lessonPlus);
    await waitForScopeIdle();
    await page.unroute("**/api/v1/teacher/papers/auto-assembly/scope");
    await total.fill("27");
    await total.blur();
    await expect(total).toHaveValue("27", { timeout: 15_000 });
    await expect(drawer.getByText(/至少需要28道/)).toBeVisible({ timeout: 15_000 });
    await page.route("**/api/v1/teacher/papers/auto-assembly/scope", async (route) => {
      inflight += 1;
      try {
        await new Promise((resolve) => setTimeout(resolve, 400));
        await route.continue();
      } catch {
        // The page may close or replace the route while a delayed count is in flight.
      } finally {
        inflight -= 1;
      }
    });
    await clickAndHold(totalPlus);
    await expect(total).toHaveValue("28");
    await expect(drawer.getByText(/至少需要28道/)).toHaveCount(0);
    await clickAndHold(totalMinus);
    await expect(total).toHaveValue("27");
    await expect(drawer.getByText(/至少需要28道/)).toBeVisible();
    await expectNoticeInFooterViewport(page, drawer, /至少需要28道/);
    await waitForScopeIdle();
    await page.unroute("**/api/v1/teacher/papers/auto-assembly/scope");
  }
});

test("自动组卷只有3道可用题时下调题目数量，加减按钮完整可见", async ({ page }) => {
  test.setTimeout(180_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await login(page);
  const fixture = await isolatedAssemblyScope(page, "科学", 3, 1);
  await startAuto(page, `自动组卷三题-${suffix}`, "科学");
  const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  await keepOnlyUnit(page, fixture.unit.name);
  await expect(drawer.getByLabel("自动组卷题目数量")).toHaveValue("3", { timeout: 15_000 });
  await expect(drawer.getByRole("button", { name: "题目数量自动合计" })).toBeVisible();
  await drawer.getByLabel("自动组卷题目数量").fill("10");
  await drawer.getByLabel("自动组卷题目数量").blur();
  await expect(drawer.getByText("所选范围只有3道可用题，题目数量已调整为3。")).toBeVisible({ timeout: 15_000 });
  await expect(drawer.getByLabel("自动组卷题目数量")).toHaveValue("3");
  await expect(drawer.getByText(/可用 3 道题/)).toBeVisible();
  await expect(drawer.locator(".lesson-unit").filter({ hasText: fixture.unit.name }).locator(".lesson-scope-row")).toHaveCount(3);
  await expectPlusInsideViewport(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(drawer).toBeVisible();
  await expectPlusInsideViewport(page);
});

async function expectFooterAligned(drawer: Locator) {
  const fields = drawer.locator(".assembly-settings-fields");
  const fieldsBox = await fields.boundingBox();
  expect(fieldsBox).toBeTruthy();
  const notice = drawer.locator(".assembly-notices .assembly-alert").first();
  if (await notice.count()) {
    const box = await notice.boundingBox();
    expect(box).toBeTruthy();
    expect(Math.abs(box!.x - fieldsBox!.x)).toBeLessThanOrEqual(2);
  }
  const start = drawer.getByRole("button", { name: "开始抽题", exact: true });
  if (await start.count()) {
    const box = await start.boundingBox();
    expect(box).toBeTruthy();
    expect(box!.x + box!.width).toBeGreaterThan(fieldsBox!.x);
  }
}

test("自动组卷底部行保持可点，范围框高度不变，底栏与内容对齐", async ({ page }) => {
  test.setTimeout(240_000);
  await login(page);
  const fixture = await isolatedAssemblyScope(page, "科学", 28, 2);
  await startAuto(page, `自动组卷布局-${suffix}`, "科学");
  const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  await keepOnlyUnit(page, fixture.unit.name);
  const unitRows = drawer.locator(".lesson-unit").filter({ hasText: fixture.unit.name }).locator(".lesson-scope-row");
  await expect(unitRows).toHaveCount(28, { timeout: 15_000 });
  await expandAssemblyLessons(drawer, fixture.unit.name);
  await expect(drawer.locator(".lesson-unit").filter({ hasText: fixture.unit.name }).locator(".lesson-count-row")).toHaveCount(28, { timeout: 15_000 });
  const total = drawer.getByLabel("自动组卷题目数量");
  await total.fill("28");
  await total.blur();
  await expect(drawer.getByRole("button", { name: "开始抽题", exact: true })).toBeEnabled({ timeout: 15_000 });
  const listed = await drawer.locator(".lesson-scope-row").count();

  for (const size of [{ width: 1440, height: 900 }, { width: 1280, height: 700 }, { width: 390, height: 844 }, { width: 375, height: 667 }]) {
    await page.setViewportSize(size);
    await expect(unitRows).toHaveCount(28);
    await expandAssemblyLessons(drawer, fixture.unit.name);
    await expect(drawer.locator(".lesson-unit").filter({ hasText: fixture.unit.name }).locator(".lesson-count-row")).toHaveCount(28);
    await expect(drawer.getByLabel("出题范围")).toHaveCount(0);
    const countBox = await drawer.getByLabel("自动组卷题目数量").boundingBox();
    const scoreBox = await drawer.getByLabel("自动组卷每题分值").boundingBox();
    expect(countBox && scoreBox).toBeTruthy();
    expect(scoreBox!.x).toBeGreaterThan(countBox!.x);
    await tickScopeLesson(page, fixture.lessons[0]!.id, fixture.lessons[0]!.name, false);
    await expect(drawer.locator(".lesson-scope-row")).toHaveCount(listed, { timeout: 15_000 });
    await expect(unitRows).toHaveCount(28);
    await expect(drawer.locator(".lesson-scope-row").filter({ hasText: fixture.lessons[0]!.name }).getByRole("checkbox")).not.toBeChecked();
    await tickScopeLesson(page, fixture.lessons[0]!.id, fixture.lessons[0]!.name, true);
    await expect(drawer.locator(".lesson-scope-row")).toHaveCount(listed, { timeout: 15_000 });
    await expandAssemblyLessons(drawer, fixture.unit.name);
    await expect(drawer.locator(".lesson-unit").filter({ hasText: fixture.unit.name }).locator(".lesson-count-row")).toHaveCount(28, { timeout: 15_000 });
    await total.fill("28");
    await total.blur();
    await expect(drawer.getByRole("button", { name: "开始抽题", exact: true })).toBeEnabled({ timeout: 15_000 });

    const body = drawer.locator(".el-drawer__body");
    const last = drawer.locator(".lesson-unit").filter({ hasText: fixture.unit.name }).locator(".lesson-count-row").last();
    await last.scrollIntoViewIfNeeded();
    const minus = last.locator(".el-input-number__decrease");
    const plus = last.locator(".el-input-number__increase");
    const before = await minus.boundingBox();
    expect(before).toBeTruthy();
    await minus.click();
    await last.scrollIntoViewIfNeeded();
    await expect(last.getByRole("spinbutton")).toHaveValue("0");
    await expect(drawer.getByLabel("自动组卷题目数量")).toHaveValue("28");
    await expect(drawer.getByText(/至少需要28道/)).toHaveCount(0);
    await expectFooterAligned(drawer);
    const afterMinus = await minus.boundingBox();
    const lastBox = await last.boundingBox();
    const footerBox = await drawer.locator(".el-drawer__footer").boundingBox();
    expect(afterMinus).toBeTruthy();
    expect(lastBox).toBeTruthy();
    expect(footerBox).toBeTruthy();
    expect(Math.abs(afterMinus!.x - before!.x)).toBeLessThanOrEqual(1);
    expect(Math.abs(afterMinus!.y - before!.y)).toBeLessThanOrEqual(1);
    expect(lastBox!.y + lastBox!.height).toBeLessThanOrEqual(footerBox!.y + 1);
    await expect(minus).toBeInViewport();
    await minus.click({ trial: true });
    await plus.click();
    await last.scrollIntoViewIfNeeded();
    await expect(last.getByRole("spinbutton")).toHaveValue("1");
    await expect(drawer.getByLabel("自动组卷题目数量")).toHaveValue("28");
    await expect(drawer.getByText(/至少需要28道/)).toHaveCount(0);
    const afterPlus = await minus.boundingBox();
    expect(Math.abs(afterPlus!.y - before!.y)).toBeLessThanOrEqual(1);
    expect((await last.boundingBox())!.y + (await last.boundingBox())!.height).toBeLessThanOrEqual((await drawer.locator(".el-drawer__footer").boundingBox())!.y + 1);

    await body.evaluate((element) => { element.scrollTop = 0; });
    await total.fill("28");
    await total.blur();
    await expect(total).toHaveValue("28", { timeout: 15_000 });
    const totalMinus = drawer.locator(".el-form-item").filter({ hasText: "题目数量" }).locator(".el-input-number__decrease");
    const totalPlus = drawer.locator(".el-form-item").filter({ hasText: "题目数量" }).locator(".el-input-number__increase");
    const topBefore = await totalMinus.boundingBox();
    await totalMinus.click();
    await expect(drawer.getByText(/至少需要28道/)).toBeVisible();
    const topDuring = await totalMinus.boundingBox();
    expect(Math.abs(topDuring!.y - topBefore!.y)).toBeLessThanOrEqual(1);
    await totalPlus.click();
    await expect(drawer.getByText(/至少需要28道/)).toHaveCount(0);
    const topAfter = await totalMinus.boundingBox();
    expect(Math.abs(topAfter!.y - topBefore!.y)).toBeLessThanOrEqual(1);

    await total.fill("27");
    await total.blur();
    await expect(drawer.getByText(/至少需要28道/)).toBeVisible({ timeout: 15_000 });
    await expectFooterAligned(drawer);
    await body.evaluate((element) => { element.style.overflowY = "scroll"; });
    await page.evaluate(() => window.dispatchEvent(new Event("resize")));
    await expectFooterAligned(drawer);
    await body.evaluate((element) => { element.style.overflowY = "overlay"; });
    await page.evaluate(() => window.dispatchEvent(new Event("resize")));
    await expectFooterAligned(drawer);
    await body.evaluate((element) => { element.style.overflowY = ""; });
    await total.fill("28");
    await total.blur();
    await expect(drawer.getByRole("button", { name: "开始抽题", exact: true })).toBeEnabled({ timeout: 15_000 });
  }

  await page.setViewportSize({ width: 1440, height: 900 });
  await drawer.getByRole("button", { name: "开始抽题", exact: true }).click();
  await expect(drawer.getByRole("button", { name: "加入试卷", exact: true })).toBeVisible({ timeout: 15_000 });
  const preview = drawer.locator(".preview-row").first();
  const add = drawer.getByRole("button", { name: "加入试卷", exact: true });
  const previewBox = await preview.boundingBox();
  const addBox = await add.boundingBox();
  expect(previewBox).toBeTruthy();
  expect(addBox).toBeTruthy();
  expect(addBox!.x + addBox!.width).toBeLessThanOrEqual(previewBox!.x + previewBox!.width + 1);
  expect(addBox!.x + addBox!.width).toBeGreaterThanOrEqual(previewBox!.x + previewBox!.width - 1);
});

test("自动组卷步骤条可回到原预览，改分配后预览不可用", async ({ page }) => {
  test.setTimeout(180_000);
  await login(page);
  const fixture = await pickerSources(page, "科学");
  const authentication = await headers(page);
  for (const [index, point] of [fixture.first.point, fixture.first.point, fixture.second.point, fixture.second.point].entries()) {
    const created = await page.request.post("/api/v1/teacher/questions", {
      headers: authentication,
      data: {
        status: "active", defaultScore: 2,
        content: {
          questionType: "single", subject: "科学",
          stem: [{ type: "text", text: `步骤预览题${index}${suffix}` }],
          options: ["A", "B"].map((id) => ({ id, content: [{ type: "text", text: `选项${id}` }] })),
          blankCount: 0, referenceAnswer: "A", rubric: "按选项给分",
          knowledgePointIds: [point.id],
        },
      },
    });
    expect(created.status(), await created.text()).toBe(201);
  }
  await startAuto(page, `自动组卷步骤-${suffix}`, "科学");
  const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  const previewStep = drawer.getByRole("button", { name: "查看预览", exact: true });
  await expect(previewStep).toBeDisabled();
  await waitAssemblyReady(page);
  await expect(drawer.getByRole("button", { name: "开始抽题", exact: true })).toBeEnabled({ timeout: 15_000 });
  await expect(previewStep).toBeDisabled();
  await drawer.getByLabel("自动组卷题目数量").fill("2");
  await drawer.getByLabel("自动组卷题目数量").blur();
  await expect(drawer.getByRole("button", { name: "开始抽题", exact: true })).toBeEnabled({ timeout: 15_000 });
  let draws = 0;
  page.on("request", (request) => { if (request.method() === "POST" && new URL(request.url()).pathname === "/api/v1/teacher/papers/auto-assembly/draw") draws += 1; });
  await drawer.getByRole("button", { name: "开始抽题", exact: true }).click();
  await expect(drawer.getByRole("button", { name: "加入试卷", exact: true })).toBeVisible({ timeout: 15_000 });
  expect(draws).toBe(1);
  await drawer.getByRole("button", { name: /^锁定/ }).first().click();
  const lockedLabel = await drawer.getByRole("button", { name: /^取消锁定/ }).first().getAttribute("aria-label");
  const stems = await drawer.locator(".preview-row .block-text").evaluateAll((rows) => rows.map((row) => row.textContent || ""));
  await drawer.getByRole("button", { name: "返回设置", exact: true }).click();
  await expect(drawer.getByRole("button", { name: "开始抽题", exact: true })).toBeVisible();
  await expect(previewStep).toBeEnabled();
  await previewStep.click();
  await expect(drawer.getByRole("button", { name: "加入试卷", exact: true })).toBeVisible();
  expect(await drawer.locator(".preview-row .block-text").evaluateAll((rows) => rows.map((row) => row.textContent || ""))).toEqual(stems);
  await expect(drawer.getByRole("button", { name: lockedLabel!, exact: true })).toBeVisible();
  expect(draws).toBe(1);
  await drawer.getByRole("button", { name: "返回设置", exact: true }).click();
  await expandAssemblyLessons(drawer);
  const lessonRows = drawer.locator(".lesson-count-row");
  let changed = lessonRows.first();
  let original = "0";
  let altered = "0";
  for (let index = 0; index < await lessonRows.count(); index++) {
    const row = lessonRows.nth(index);
    const spin = row.getByRole("spinbutton");
    if (await spin.count() === 0) continue;
    const value = await spin.inputValue();
    const usable = Number((await row.locator(".lesson-usable").innerText()).replace(/\D/g, ""));
    if (Number(value) < usable) {
      changed = row;
      original = value;
      altered = String(Number(value) + 1);
      break;
    }
  }
  const firstCount = changed.getByRole("spinbutton");
  expect(altered).not.toBe(original);
  await firstCount.fill(altered);
  await firstCount.blur();
  await expect(firstCount).toHaveValue(altered);
  await expect(previewStep).toBeDisabled();
  await firstCount.fill(original);
  await firstCount.blur();
  await expect(drawer.getByRole("button", { name: "开始抽题", exact: true })).toBeEnabled({ timeout: 15_000 });
  await expect(previewStep).toBeEnabled({ timeout: 15_000 });
  await previewStep.click();
  expect(await drawer.locator(".preview-row .block-text").evaluateAll((rows) => rows.map((row) => row.textContent || ""))).toEqual(stems);
  expect(draws).toBe(1);
});

test("自动组卷预览和保存后的试卷都按教材课时顺序", async ({ page }) => {
  test.setTimeout(180_000);
  await login(page);
  const fixture = await pickerSources(page, "科学");
  await startAuto(page, `自动组卷顺序-${suffix}`, "科学");
  const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  await uncheckAllUnits(page);
  await tickScopeLesson(page, fixture.first.lesson.id, fixture.first.lesson.name, true);
  await tickScopeLesson(page, fixture.second.lesson.id, fixture.second.lesson.name, true);
  await expect(drawer.getByRole("button", { name: "开始抽题", exact: true })).toBeEnabled({ timeout: 15_000 });
  await expandAssemblyLessons(drawer);
  await drawer.getByLabel(fixture.first.point.name + "题数").fill("1");
  await drawer.getByLabel(fixture.first.point.name + "题数").blur();
  await drawer.getByLabel(fixture.second.point.name + "题数").fill("1");
  await drawer.getByLabel(fixture.second.point.name + "题数").blur();
  await expect(drawer.getByRole("button", { name: "开始抽题", exact: true })).toBeEnabled({ timeout: 15_000 });
  await page.route("**/api/v1/teacher/papers/auto-assembly/draw", async (route) => {
    const response = await route.fetch();
    const body = await response.json() as { items: { lessonId: string }[] };
    await route.fulfill({ response, json: { ...body, items: body.items.slice().reverse() } });
  });
  await drawer.getByRole("button", { name: "开始抽题", exact: true }).click();
  await expect(drawer.getByRole("button", { name: "加入试卷", exact: true })).toBeVisible({ timeout: 15_000 });
  const previewLessons = await drawer.locator(".preview-lesson").allTextContents();
  expect(previewLessons[0]).toBe(fixture.first.lesson.name);
  expect(previewLessons.at(-1)).toBe(fixture.second.lesson.name);
  const previewStems = await drawer.locator(".preview-row").evaluateAll((rows) => rows.map((row) => row.querySelector(".block-text")?.textContent || ""));
  await drawer.getByRole("button", { name: "加入试卷", exact: true }).click();
  await expect(drawer).toBeHidden();
  await expect(page.locator(".paper-queue-row")).toHaveCount(previewStems.length);
  for (const [index, stem] of previewStems.entries()) await expect(page.locator(".paper-queue-row").nth(index)).toContainText(stem);
  const paperId = await save(page);
  await page.goto(`/live/teacher/papers/${paperId}/edit`);
  await expect(page.locator(".paper-queue-row")).toHaveCount(previewStems.length);
  for (const [index, stem] of previewStems.entries()) await expect(page.locator(".paper-queue-row").nth(index)).toContainText(stem);
});

test("自动组卷取消整册勾选时仍提示将去掉的锁定题", async ({ page }) => {
  test.setTimeout(180_000);
  await login(page);
  const fixture = await pickerSources(page, "科学");
  const authentication = await headers(page);
  for (const point of [fixture.first.point, fixture.second.point]) {
    const created = await page.request.post("/api/v1/teacher/questions", {
      headers: authentication,
      data: {
        status: "active", defaultScore: 2,
        content: {
          questionType: "essay", subject: "科学", stem: [{ type: "text", text: `锁定范围${suffix}${point.id.slice(0, 4)}` }],
          options: [], blankCount: 0, referenceAnswer: "说明。", rubric: "", knowledgePointIds: [point.id],
        },
      },
    });
    expect(created.status(), await created.text()).toBe(201);
  }
  await startAuto(page, `自动组卷锁定范围-${suffix}`, "科学");
  const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  await keepOnlyUnit(page, fixture.unit.name);
  await expect(drawer.getByRole("button", { name: "开始抽题", exact: true })).toBeEnabled({ timeout: 15_000 });
  await drawer.getByRole("button", { name: "开始抽题", exact: true }).click();
  await expect(drawer.getByRole("button", { name: "加入试卷", exact: true })).toBeVisible({ timeout: 15_000 });
  await drawer.getByRole("button", { name: /^锁定/ }).first().click();
  await drawer.getByRole("button", { name: "返回设置", exact: true }).click();
  await expect(drawer.getByRole("button", { name: "开始抽题", exact: true })).toBeEnabled({ timeout: 15_000 });
  await tickScopeNode(page, fixture.unit.name, false);
  await expect(drawer.getByText(/取消勾选后将去掉已锁定的题目/)).toBeVisible();
  await expect(drawer.locator(".lesson-unit").filter({ hasText: fixture.unit.name }).locator(".lesson-scope-row").first()).toBeVisible();
  await expect(drawer.getByRole("region", { name: "自动组卷设置" }).getByText("请先勾选出题范围。")).toBeVisible();
});

test("自动组卷预览按钮、范围 Esc、手机点选和加入后滚动", async ({ page }) => {
  test.setTimeout(240_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await login(page);
  const fixture = await isolatedAssemblyScope(page, "科学", 12, 1);
  await startAuto(page, `自动组卷Esc-${suffix}`, "科学");
  const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  await waitAssemblyReady(page);
  await expect(drawer.getByLabel("出题范围")).toHaveCount(0);
  await keepOnlyUnit(page, fixture.unit.name);
  await page.keyboard.press("Escape");
  await expect(drawer).toBeHidden();

  await page.getByRole("button", { name: "自动组卷", exact: true }).click();
  const previewDrawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  await expect(previewDrawer).toBeVisible();
  const panel = await previewDrawer.boundingBox();
  expect(panel).toBeTruthy();
  expect(Math.abs(panel!.width - (1440 - 224) * 5 / 7)).toBeLessThanOrEqual(2);
  await previewDrawer.getByRole("button", { name: "关闭此对话框", exact: true }).click();
  await expect(previewDrawer).toBeHidden();
  await page.getByTestId("live-sidebar-toggle").click();
  await expect(page.getByTestId("live-sidebar")).toHaveAttribute("data-collapsed", "true");
  await page.getByRole("button", { name: "自动组卷", exact: true }).click();
  await expect(previewDrawer).toBeVisible();
  const collapsedPanel = await previewDrawer.boundingBox();
  expect(collapsedPanel).toBeTruthy();
  expect(Math.abs(collapsedPanel!.width - (1440 - 72) * 5 / 7)).toBeLessThanOrEqual(2);
  await previewDrawer.getByRole("button", { name: "关闭此对话框", exact: true }).click();
  await expect(previewDrawer).toBeHidden();
  await page.getByTestId("live-sidebar-toggle").click();
  await expect(page.getByTestId("live-sidebar")).toHaveAttribute("data-collapsed", "false");
  await page.getByRole("button", { name: "自动组卷", exact: true }).click();
  await expect(previewDrawer).toBeVisible();
  await keepOnlyUnit(page, fixture.unit.name);
  await previewDrawer.getByLabel("自动组卷题目数量").fill("2");
  await previewDrawer.getByLabel("自动组卷题目数量").blur();
  await expect(previewDrawer.getByRole("button", { name: "开始抽题", exact: true })).toBeEnabled({ timeout: 15_000 });
  await expandAssemblyLessons(previewDrawer, fixture.unit.name);
  await expect.poll(async () => {
    const total = Number(await previewDrawer.getByLabel("自动组卷题目数量").inputValue());
    const counts = await previewDrawer.locator(".lesson-count-row input").evaluateAll((inputs) => inputs.map((input) => Number((input as HTMLInputElement).value)));
    return counts.length > 0 && counts.reduce((sum, value) => sum + value, 0) === total;
  }).toBe(true);
  await previewDrawer.getByRole("button", { name: "开始抽题", exact: true }).click();
  await expect(previewDrawer.getByRole("button", { name: "加入试卷", exact: true })).toBeVisible({ timeout: 15_000 });
  const row = previewDrawer.locator(".preview-row").first();
  const lock = row.getByRole("button", { name: /^锁定/ });
  const swap = row.getByRole("button", { name: /^更换/ });
  const answer = row.locator(".reference-panel");
  const lockBox = await lock.boundingBox();
  const swapBox = await swap.boundingBox();
  const answerBox = await answer.boundingBox();
  expect(lockBox && swapBox && answerBox).toBeTruthy();
  expect(lockBox!.height).toBeGreaterThanOrEqual(40);
  expect(swapBox!.height).toBeGreaterThanOrEqual(40);
  expect(lockBox!.width).toBeGreaterThanOrEqual(88);
  expect(swapBox!.width).toBeGreaterThanOrEqual(88);
  expect(lockBox!.y - (answerBox!.y + answerBox!.height)).toBeGreaterThanOrEqual(11);
  expect(swapBox!.x - (lockBox!.x + lockBox!.width)).toBeGreaterThanOrEqual(11);
  expect(await lock.evaluate((element) => Number.parseFloat(getComputedStyle(element).fontSize))).toBeGreaterThanOrEqual(16);
  expect(await lock.getAttribute("aria-pressed")).toBe("false");
  const swapBefore = swapBox!.x;
  await lock.click();
  const unlock = row.getByRole("button", { name: /^取消锁定/ });
  await expect(unlock).toBeVisible();
  await expect(unlock).toHaveAttribute("aria-pressed", "true");
  const unlockBox = await unlock.boundingBox();
  const swapAfter = await swap.boundingBox();
  expect(unlockBox).toBeTruthy();
  expect(swapAfter).toBeTruthy();
  expect(Math.abs(unlockBox!.width - lockBox!.width)).toBeLessThanOrEqual(1);
  expect(Math.abs(swapAfter!.x - swapBefore)).toBeLessThanOrEqual(1);
  await page.mouse.move(0, 0);
  const lockedStyle = await unlock.evaluate((element) => {
    const style = getComputedStyle(element);
    return { background: style.backgroundColor, color: style.color };
  });
  expect(lockedStyle.background).toBe("rgb(15, 118, 110)");
  expect(lockedStyle.color).toBe("rgb(255, 255, 255)");
  await previewDrawer.getByRole("button", { name: "关闭此对话框", exact: true }).click();
  await expect(previewDrawer).toBeHidden();

  for (const size of [{ width: 375, height: 667 }, { width: 390, height: 844 }]) {
    await page.setViewportSize(size);
    await startAuto(page, `自动组卷点选${size.width}-${suffix}`, "科学");
    const phoneDrawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
    await keepOnlyUnit(page, fixture.unit.name);
    await tickScopeLesson(page, fixture.lessons[0]!.id, fixture.lessons[0]!.name, false);
    await expect(phoneDrawer.getByLabel("出题范围")).toHaveCount(0);
    await expect(phoneDrawer.locator(".lesson-scope-row").filter({ hasText: fixture.lessons[0]!.name })).toBeVisible();
    await expect(phoneDrawer.locator(".lesson-scope-row").filter({ hasText: fixture.lessons[0]!.name }).getByRole("checkbox")).not.toBeChecked();
    await expect(phoneDrawer.getByText("请先勾选出题范围。")).toHaveCount(0);
    await phoneDrawer.getByRole("button", { name: "关闭此对话框", exact: true }).click();
    await expect(phoneDrawer).toBeHidden();

    await page.evaluate(() => { document.body.style.minHeight = "2200px"; window.scrollTo(0, 240); });
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(240);
    await page.getByRole("button", { name: "自动组卷", exact: true }).click();
    const again = page.getByRole("dialog", { name: "自动组卷", exact: true });
    await expect(again).toBeVisible();
    await keepOnlyUnit(page, fixture.unit.name);
    await again.getByLabel("自动组卷题目数量").fill("2");
    await again.getByLabel("自动组卷题目数量").blur();
    await expect(again.getByRole("button", { name: "开始抽题", exact: true })).toBeEnabled({ timeout: 15_000 });
    await again.getByRole("button", { name: "开始抽题", exact: true }).click();
    await expect(again.getByRole("button", { name: "加入试卷", exact: true })).toBeVisible({ timeout: 15_000 });
    if (size.width === 390) {
      const phoneRow = again.locator(".preview-row").first();
      const beforeLock = await phoneRow.boundingBox();
      const below = again.locator(".preview-row").nth(1);
      const belowBefore = await below.boundingBox();
      await phoneRow.getByRole("button", { name: /^锁定/ }).click();
      await expect(phoneRow.getByRole("button", { name: /^取消锁定/ })).toHaveAttribute("aria-pressed", "true");
      await expect(phoneRow.getByText("已锁定", { exact: true })).toHaveCount(0);
      const afterLock = await phoneRow.boundingBox();
      const belowAfter = await below.boundingBox();
      expect(beforeLock && afterLock && belowBefore && belowAfter).toBeTruthy();
      expect(Math.abs(afterLock!.height - beforeLock!.height)).toBeLessThanOrEqual(1);
      expect(Math.abs(belowAfter!.y - belowBefore!.y)).toBeLessThanOrEqual(1);
    }
    expect(await page.evaluate(() => window.scrollY)).toBe(240);
    await again.getByRole("button", { name: "加入试卷", exact: true }).click();
    await expect(again).toBeHidden();
    await expect(page.locator(".paper-queue-row")).toHaveCount(2);
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(240);
  }
  await page.setViewportSize({ width: 1440, height: 900 });
});

test("五年级试卷的手动选题和自动组卷都看不到六年级册书和题目", async ({ page }) => {
  await login(page);
  const authentication = await headers(page);
  const tag = randomBytes(3).toString("hex");
  async function node(data: Record<string, unknown>): Promise<KnowledgeNode> {
    const response = await page.request.post("/api/v1/teacher/knowledge-nodes", { headers: authentication, data });
    expect(response.status(), await response.text()).toBe(201);
    return response.json();
  }
  const directory = await page.request.get("/api/v1/teacher/knowledge-nodes");
  expect(directory.status()).toBe(200);
  const { items } = await directory.json() as { items: KnowledgeNode[] };
  const book5 = items.find((item) => item.nodeType === "book" && item.subject === "科学" && item.name === "五年级上册" && item.status === "active");
  if (!book5) throw new Error("五年级选题验收缺少五年级上册");
  const existingGrade6 = items.filter((item) => item.nodeType === "book" && item.subject === "科学" && item.gradeLevel === 6 && item.status === "active");
  const book6 = existingGrade6[0]
    ?? await node({ nodeType: "book", parentId: null, name: "六年级上册", subject: "科学", publisher: "验证出版社", edition: "验证版", gradeLevel: 6, volume: "上册", sortOrder: 80 });
  const grade6Books = existingGrade6.length ? existingGrade6 : [book6];
  const unit5 = await node({ nodeType: "unit", parentId: book5.id, name: `五年级单元${suffix}${tag}`, sortOrder: 90 });
  const lesson5 = await node({ nodeType: "lesson", parentId: unit5.id, name: `五年级课${suffix}${tag}`, sortOrder: 1 });
  const point5 = await node({ nodeType: "point", parentId: lesson5.id, name: `五年级点${suffix}${tag}`, contentScope: "project_extension", description: "五年级选题验收。" });
  const unit6 = await node({ nodeType: "unit", parentId: book6.id, name: `六年级单元${suffix}${tag}`, sortOrder: 90 });
  const lesson6 = await node({ nodeType: "lesson", parentId: unit6.id, name: `六年级课${suffix}${tag}`, sortOrder: 1 });
  const point6 = await node({ nodeType: "point", parentId: lesson6.id, name: `六年级点${suffix}${tag}`, contentScope: "project_extension", description: "六年级选题验收。" });
  async function question(stem: string, pointId: string) {
    const response = await page.request.post("/api/v1/teacher/questions", {
      headers: authentication,
      data: { defaultScore: 2, content: { questionType: "essay", subject: "科学", stem: [{ type: "text", text: stem }], options: [], blankCount: 0, referenceAnswer: "说明。", rubric: "", knowledgePointIds: [pointId] } },
    });
    expect(response.status(), await response.text()).toBe(201);
  }
  const stem5 = `五年级可见题${suffix}${tag}`;
  const stem6 = `六年级隐藏题${suffix}${tag}`;
  await question(stem5, point5.id);
  await question(stem6, point6.id);
  await page.goto("/live/teacher/papers/new");
  const dialog = page.getByRole("dialog", { name: "新建试卷", exact: true });
  await paperField(dialog, "试卷名称").fill(`五年级选题-${suffix}`);
  await chooseSubject(paperField(dialog, "试卷学科"), "科学");
  const grade = dialog.getByRole("combobox", { name: "试卷年级", exact: true });
  await grade.focus();
  await grade.press("ArrowDown");
  await page.getByRole("option", { name: "5年级", exact: true }).click();
  await beginPaper(page, dialog);
  const picker = page.getByTestId("paper-picker");
  await expect(picker.locator(`.directory-label.book-label[title="${book5.name}（${book5.publisher}${book5.edition}）"]`)).toBeVisible();
  for (const book of grade6Books) await expect(picker.locator(`.directory-label.book-label[title="${book.name}（${book.publisher}${book.edition}）"]`)).toHaveCount(0);
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.screenshot({ path: "/opt/cursor/artifacts/grade5-manual-picker.png", fullPage: true });
  await picker.getByLabel("搜索范围").selectOption("all");
  await picker.getByLabel("题库关键词").fill(stem6);
  await picker.getByRole("button", { name: "查询题目", exact: true }).click();
  const results = picker.getByTestId("question-bank-results");
  await expect(results.getByText("没有符合条件的题目")).toBeVisible();
  await expect(results.getByText(stem6)).toHaveCount(0);
  await picker.getByLabel("题库关键词").fill(stem5);
  await picker.getByRole("button", { name: "查询题目", exact: true }).click();
  await expect(results.getByText(stem5)).toBeVisible();
  await page.getByRole("button", { name: "自动组卷", exact: true }).click();
  const drawer = page.getByRole("dialog", { name: "自动组卷", exact: true });
  await waitAssemblyReady(page);
  await expect(drawer.getByLabel("出题范围")).toHaveCount(0);
  await expect(drawer.locator(".lesson-scope-row").filter({ hasText: lesson5.name })).toBeVisible();
  await expect(drawer.locator(".lesson-scope-row").filter({ hasText: lesson6.name })).toHaveCount(0);
  for (const book of grade6Books) await expect(drawer.getByText(book.name, { exact: true })).toHaveCount(0);
  await page.screenshot({ path: "/opt/cursor/artifacts/grade5-assembly-scope.png", fullPage: true });
});

test("真实试卷按创建者隔离，学生不显示教师试卷入口", async ({ page, browser }) => {
  await login(page); await start(page, `隔离-${suffix}`, "科学"); const id = await save(page);
  for (const credentials of [teacherB, student]) {
    const context = await browser.newContext({ baseURL });
    try { const other = await context.newPage(); await login(other, credentials); const response = await context.request.get(`/api/v1/teacher/papers/${id}`); expect([403, 404]).toContain(response.status()); await other.goto(`/live/teacher/papers/${id}/edit`); if (credentials === student) { await expect(other).toHaveURL(/\/live\/student\/tasks$/); await expect(other.getByTestId("live-sidebar")).toHaveCount(0); } else { await expect(other.getByRole("button", { name: "修改试卷信息", exact: true })).toHaveCount(0); await expect(other.getByTestId("paper-picker")).toHaveCount(0); await expect(other.getByRole("button", { name: "保存整卷", exact: true })).toHaveCount(0); } }
    finally { await context.close(); }
  }
});
