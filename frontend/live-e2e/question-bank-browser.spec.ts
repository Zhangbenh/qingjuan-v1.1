import { randomBytes } from "node:crypto";
import { expect, test, type Locator, type Page, type Route } from "@playwright/test";
import type { KnowledgeNode } from "../src/live/knowledge/types";
import type { ContentBlock } from "../src/live/questions/types";

const teacher = {
  login: process.env.QINGJUAN_E2E_TEACHER_A_LOGIN,
  password: process.env.QINGJUAN_E2E_TEACHER_A_PASSWORD,
};

test.skip(
  process.env.QINGJUAN_E2E_DISPOSABLE !== "1" ||
    !process.env.QINGJUAN_BACKEND_URL ||
    !teacher.login ||
    !teacher.password,
  "题库目录验收只写入隔离的临时数据库",
);
test.setTimeout(120_000);

async function seedBank(page: Page) {
  const suffix = randomBytes(4).toString("hex");
  const subject = `题库验收${suffix}`;
  const keyword = `检索样题${suffix}`;
  const shortStem = `${keyword}跨册多知识点`;
  const choices = ["按相同的条件重复测量", "只记录一次观察结果", "同时改变两个实验条件"];
  const longLead = `${keyword}首点专属`;
  const longTail = `归纳全部实验结论${suffix}`;
  const fullReference = "根据实验记录说明。";
  const origin = new URL(page.url()).origin;
  const me = await page.request.get("/api/v1/me");
  expect(me.status()).toBe(200);
  const { csrfToken } = await me.json() as { csrfToken: string };
  const headers = { "X-CSRF-Token": csrfToken, Origin: origin, Referer: `${origin}/live/teacher/questions` };

  async function node(data: Record<string, unknown>): Promise<KnowledgeNode> {
    const response = await page.request.post("/api/v1/teacher/knowledge-nodes", { headers, data });
    expect(response.status(), await response.text()).toBe(201);
    return response.json();
  }
  function book(label: string, gradeLevel: number) {
    return node({
      nodeType: "book", parentId: null, name: `${label}${suffix}`,
      sortOrder: gradeLevel, subject, publisher: "E2E", edition: "题库目录版", gradeLevel, volume: "上册",
    });
  }
  async function branch(book: KnowledgeNode, label: string, sortOrder: number) {
    const unit = await node({ nodeType: "unit", parentId: book.id, name: `${label}单元${suffix}`, sortOrder });
    const lesson = await node({ nodeType: "lesson", parentId: unit.id, name: `${label}课时${suffix}` });
    const point = await node({
      nodeType: "point", parentId: lesson.id, name: `${label}知识点${suffix}`,
      contentScope: "project_extension", description: "独立临时数据库中的题库目录验收。",
    });
    return { book, unit, lesson, point };
  }
  async function question(
    stem: string | string[],
    points: KnowledgeNode[],
    status: "active" | "draft" = "active",
    choiceTexts: string[] = [],
    imageId?: string,
  ) {
    const stemTexts = typeof stem === "string" ? [stem] : stem;
    const blocks = stemTexts.map<ContentBlock>((text) => ({ type: "text", text }));
    if (imageId) blocks.splice(1, 0, { type: "image", mediaId: imageId, alt: "实验记录图" });
    const options = choiceTexts.map((text, index) => ({
      id: "ABCD"[index], content: [{ type: "text", text }],
    }));
    const response = await page.request.post("/api/v1/teacher/questions", {
      headers,
      data: {
        defaultScore: 2, status,
        content: {
          questionType: options.length ? "single" : "essay",
          subject,
          stem: blocks,
          options, blankCount: 0, referenceAnswer: options.length ? "A" : fullReference, rubric: "",
          knowledgePointIds: points.map((point) => point.id),
        },
      },
    });
    expect(response.status(), await response.text()).toBe(201);
    return (await response.json() as { id: string }).id;
  }

  const emptyBook = await book("先序空册", 3);
  const firstBook = await book("第一有题册", 4);
  const secondBook = await book("第二有题册", 5);
  const left = await branch(firstBook, "第一", 1);
  const right = await branch(firstBook, "第二", 2);
  const other = await branch(secondBook, "第三", 1);
  const encoded = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 320;
    canvas.height = 200;
    const drawing = canvas.getContext("2d")!;
    drawing.fillStyle = "#087368";
    drawing.fillRect(0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/png").split(",")[1]!;
  });
  const upload = await page.request.post("/api/v1/teacher/media", { headers, multipart: {
    file: { name: "experiment.png", mimeType: "image/png", buffer: Buffer.from(encoded, "base64") },
  } });
  expect(upload.status(), await upload.text()).toBe(201);
  const { mediaId: imageId } = await upload.json() as { mediaId: string };
  expect(imageId).toBeTruthy();
  const longStem = [longLead, ...Array.from({ length: 18 }, (_, index) => `请结合第${index + 1}次实验记录比较观察结果。`), longTail];
  const oldest = await question(longStem, [left.point], "active", [], imageId);
  const leftExtra: string[] = [], rightExtra: string[] = [];
  for (let index = 1; index <= 12; index++) {
    leftExtra.unshift(await question(`首点长列表${suffix}-${index}`, [left.point]));
    rightExtra.unshift(await question(`次点长列表${suffix}-${index}`, [right.point]));
  }
  const rightOnly = await question(`${keyword}次点专属`, [right.point]);
  const otherOnly = await question(`${keyword}外册专属`, [other.point]);
  const shared = await question(shortStem, [left.point, right.point, other.point], "active", choices);
  const unclassified = await question(`${keyword}未分类草稿`, [], "draft");
  return {
    emptyBook, left, right, other, oldest, leftExtra, rightExtra, rightOnly, otherOnly,
    shared, unclassified, keyword, shortStem, choices, longLead, longTail, fullReference,
  };
}

function rows(container: Locator) { return container.locator("[data-question-id]"); }
function question(container: Locator, id: string) { return container.locator(`[data-question-id="${id}"]`); }
async function rowIds(container: Locator) {
  return rows(container).evaluateAll((items) => items.map((item) => item.getAttribute("data-question-id")));
}

test("题库按册书连续浏览，保留返回位置，分范围查同题并跳转每条目录路径", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 1440, height: 720 });
  await page.goto("/live/login");
  await page.getByLabel("账号", { exact: true }).fill(teacher.login!);
  await page.getByLabel("密码", { exact: true }).fill(teacher.password!);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page.getByTestId("live-identity")).toBeVisible();
  const fixture = await seedBank(page);

  await page.goto("/live/teacher/questions");
  const directory = page.getByRole("navigation", { name: "知识目录", exact: true });
  const scroll = page.getByTestId("question-bank-scroll");
  const section = (node: KnowledgeNode) => scroll.locator(`#knowledge-${node.id}`);
  const nodeButton = (node: KnowledgeNode) => directory.getByRole("button", { name: node.name, exact: true });
  async function selectPoint(branch: typeof fixture.left) {
    await nodeButton(branch.unit).click();
    await nodeButton(branch.lesson).click();
    await nodeButton(branch.point).click();
  }
  const position = () => scroll.evaluate((element) => element.scrollTop);
  const readingOffset = (row: Locator) => row.evaluate((element) =>
    element.getBoundingClientRect().top - element.closest('[data-testid="question-bank-scroll"]')!.getBoundingClientRect().top,
  );
  const leftSection = section(fixture.left.point);
  const rightSection = section(fixture.right.point);
  await expect(leftSection).toBeAttached();
  await expect(rightSection).toBeAttached();
  await expect(section(fixture.emptyBook)).toHaveCount(0);
  await expect(section(fixture.other.point)).toHaveCount(0);
  await expect.poll(() => rowIds(leftSection)).toEqual([fixture.shared, ...fixture.leftExtra, fixture.oldest]);

  const shortFace = question(leftSection, fixture.shared).getByTestId("bank-question-face");
  await expect(shortFace).toBeVisible();
  await expect(shortFace).toContainText(fixture.shortStem);
  for (const option of fixture.choices) await expect(shortFace).toContainText(option);
  await page.screenshot({ path: testInfo.outputPath("question-bank-hierarchy.png"), animations: "disabled" });

  const longRow = question(leftSection, fixture.oldest);
  const longFace = longRow.getByTestId("bank-question-face");
  await expect(longFace).toContainText(fixture.longLead);
  await expect(longFace).not.toContainText(fixture.fullReference);
  await longFace.scrollIntoViewIfNeeded();
  const thumbnail = longFace.getByRole("img", { name: "实验记录图" });
  await expect(thumbnail).toBeVisible();
  await expect.poll(() => thumbnail.evaluate((image: HTMLImageElement) => image.naturalWidth > 0 && image.height < image.naturalHeight)).toBe(true);
  await expect.poll(() => longFace.evaluate((element) => element.scrollHeight - element.clientHeight)).toBeGreaterThan(0);
  await longRow.getByRole("button", { name: "预览题目", exact: true }).click();
  const preview = page.getByRole("dialog", { name: "题目预览", exact: true });
  await expect(preview.getByText(fixture.longTail, { exact: true })).toBeVisible();
  await expect(preview.getByText(fixture.fullReference, { exact: true })).toBeVisible();
  await preview.getByRole("button", { name: "关闭此对话框", exact: true }).click();
  await expect(preview).toBeHidden();

  await selectPoint(fixture.right);
  await expect.poll(() => rowIds(rightSection)).toEqual([fixture.shared, fixture.rightOnly, ...fixture.rightExtra]);
  await expect(question(scroll, fixture.shared)).toHaveCount(2);
  await expect.poll(position).toBeGreaterThan(0);
  await expect(rightSection.getByText(fixture.right.point.name, { exact: true }).first()).toBeInViewport();
  await expect(leftSection).toBeAttached();
  await page.screenshot({ path: testInfo.outputPath("question-bank-directory.png"), animations: "disabled" });
  const jumpPosition = await position();
  await scroll.hover();
  await page.mouse.wheel(0, 91);
  await expect.poll(position).toBeGreaterThan(jumpPosition);
  // A preceding lesson may still be unloaded. Verify the same visible content at
  // the same viewport offset, independent of the preceding sections' height.
  const readingAnchor = question(rightSection, fixture.rightOnly);
  const savedPosition = await readingOffset(readingAnchor);
  const sidebar = page.getByRole("navigation", { name: "真实服务导航", exact: true });
  await sidebar.getByRole("link", { name: "工作台", exact: true }).click();
  await expect(page).toHaveURL(/\/live\/teacher\/workbench$/);
  await sidebar.getByRole("link", { name: "我的题库", exact: true }).click();
  await expect(rightSection).toBeAttached();
  await expect.poll(async () => Math.abs((await readingOffset(readingAnchor)) - savedPosition)).toBeLessThanOrEqual(2);

  await page.reload();
  await expect(rightSection).toBeAttached();
  await expect.poll(async () => Math.abs((await readingOffset(readingAnchor)) - savedPosition)).toBeLessThanOrEqual(2);

  const edit = question(rightSection, fixture.shared).getByRole("button", { name: /^编辑(?:题目)?$/ });
  await edit.scrollIntoViewIfNeeded();
  const editAnchor = question(rightSection, fixture.shared);
  const editPosition = await readingOffset(editAnchor);
  await edit.click();
  await expect(page).toHaveURL(new RegExp(`/live/teacher/questions/${fixture.shared}/edit(?:\\?|$)`));
  await page.getByRole("link", { name: "← 我的题库", exact: true }).click();
  await expect(question(rightSection, fixture.shared)).toBeInViewport();
  await expect.poll(async () => Math.abs((await readingOffset(editAnchor)) - editPosition)).toBeLessThanOrEqual(2);

  const keyword = page.getByRole("textbox", { name: "题库关键词", exact: true });
  const scope = page.getByRole("combobox", { name: "搜索范围", exact: true });
  const results = page.getByTestId("question-bank-results");
  const submit = page.getByRole("button", { name: "查询题目", exact: true });
  async function search(range: "book" | "directory" | "all", ids: string[]) {
    await scope.selectOption(range);
    await keyword.fill(fixture.keyword);
    await submit.click();
    await expect(results).toBeVisible();
    await expect.poll(async () => (await rowIds(results)).sort()).toEqual([...ids].sort());
  }
  const typedKeyword = `${fixture.keyword}尚未查询`;
  await keyword.fill(typedKeyword);
  await selectPoint(fixture.left);
  await expect(results).toBeHidden();
  await expect(keyword).toHaveValue(typedKeyword);
  await selectPoint(fixture.right);
  await search("book", [fixture.oldest, fixture.rightOnly, fixture.shared]);
  await search("directory", [fixture.rightOnly, fixture.shared]);
  await selectPoint(fixture.left);
  await expect(results).toBeHidden();
  await expect(keyword).toHaveValue(fixture.keyword);
  await expect(scope).toHaveValue("directory");
  await submit.click();
  await expect.poll(async () => (await rowIds(results)).sort()).toEqual([fixture.oldest, fixture.shared].sort());
  const allMatches = [fixture.oldest, fixture.rightOnly, fixture.otherOnly, fixture.shared, fixture.unclassified];
  await search("all", allMatches);

  const sharedResult = question(results, fixture.shared);
  await expect(sharedResult).toHaveCount(1);
  function pathFor(branch: typeof fixture.left) {
    return sharedResult.getByRole("button", { name: new RegExp(branch.point.name) });
  }
  for (const branch of [fixture.left, fixture.right, fixture.other]) {
    const path = pathFor(branch);
    await expect(path).toHaveCount(1);
    for (const node of [branch.book, branch.unit, branch.lesson]) await expect(path).toContainText(node.name);
  }

  await page.getByRole("button", { name: "清除搜索", exact: true }).click();
  await expect(results).toBeHidden();
  await expect(keyword).toHaveValue("");
  await expect(rightSection).toBeAttached();
  await search("all", allMatches);
  await pathFor(fixture.left).click();
  await expect(results).toBeHidden();
  await expect(question(section(fixture.left.point), fixture.shared)).toBeInViewport();
  await expect(rightSection).toBeAttached();

  await search("all", allMatches);
  await pathFor(fixture.other).click();
  await expect(results).toBeHidden();
  await expect(question(section(fixture.other.point), fixture.shared)).toBeInViewport();
  await expect(leftSection).toHaveCount(0);
  await page.reload();
  await expect(question(section(fixture.other.point), fixture.shared)).toBeVisible();
  await expect(leftSection).toHaveCount(0);

  const delayedKeyword = `${fixture.keyword}迟到`;
  const delayedSearch = (url: URL) =>
    url.pathname === "/api/v1/teacher/questions" && url.searchParams.get("keyword") === delayedKeyword;
  let release!: () => void;
  const hold = new Promise<void>((resolve) => { release = resolve; });
  const handler = async (route: Route) => {
    await hold;
    // The app may have already aborted the held browser request.
    await route.abort().catch(() => {});
  };
  await page.route(delayedSearch, handler);
  try {
    const requested = page.waitForRequest((request) => delayedSearch(new URL(request.url())));
    await scope.selectOption("all");
    await keyword.fill(delayedKeyword);
    await submit.click();
    await requested;
    await nodeButton(fixture.other.point).click();
    await expect(results).toBeHidden();
    await expect(keyword).toHaveValue(delayedKeyword);
    await expect(submit).toBeEnabled();
    await search("all", allMatches);
  } finally {
    release();
    await page.unroute(delayedSearch, handler);
  }
});
