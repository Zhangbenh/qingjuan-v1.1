import { requestSessionCheck } from "./session-sync";
import { expect, test, type Page } from "@playwright/test";
import { knowledgeNodeRow, setKnowledgeNode } from "./knowledge-support";
import type { ImportJob } from "../src/live/question-imports/types";

interface Item { questionId: string; importKey: string; sourceNumber: string; title: string }
interface Fixture {
  jobId: string; bookId: string; packageId: string;
  items: Record<"fresh" | "image" | "failed" | "stale" | "active" | "empty", Item>;
  points: { id: string; name: string }[]; longWarning: string;
}
const credentials = {
  login: process.env.QINGJUAN_E2E_TEACHER_A_LOGIN,
  password: process.env.QINGJUAN_E2E_TEACHER_A_PASSWORD,
};
const fixture = process.env.QINGJUAN_E2E_IMPORT_REVIEW_FIXTURE
  ? JSON.parse(process.env.QINGJUAN_E2E_IMPORT_REVIEW_FIXTURE) as Fixture : null;
test.skip(process.env.QINGJUAN_E2E_DISPOSABLE !== "1" || !process.env.QINGJUAN_BACKEND_URL
  || !credentials.login || !credentials.password || !fixture, "连续校对仅在运行器的隔离库执行");
test.setTimeout(90_000);

async function login(page: Page) {
  await page.goto("/live/login");
  await submitLogin(page);
}
async function submitLogin(page: Page, account = credentials) {
  await expect(page.getByRole("heading", { name: "登录青卷", exact: true })).toBeVisible();
  await page.getByLabel("账号", { exact: true }).fill(account.login!);
  await page.getByLabel("密码", { exact: true }).fill(account.password!);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page.getByTestId("live-identity")).toBeVisible();
}
async function open(page: Page, query = "") {
  await login(page);
  await page.goto(`/live/teacher/questions/imports/${fixture!.jobId}${query}`);
  await expect(page.getByTestId("import-review-summary")).toBeVisible();
}
function card(page: Page, item: Item) { return page.locator(`article[data-import-key="${item.importKey}"]`); }
async function expand(page: Page, item: Item) {
  await card(page, item).locator("details.review-correction > summary").click();
  await expect(card(page, item).getByTestId("import-review-detail")).toBeVisible();
}
async function record(page: Page, item: Item) {
  const response = await page.request.get(`/api/v1/teacher/questions/${item.questionId}`);
  expect(response.status()).toBe(200);
  return response.json();
}
const mediaRequest = (url: string) => /\/api\/v1\/media\/[^/]+\/content/.test(new URL(url).pathname);
const knowledgeCatalogRequest = (url: string) => new URL(url).pathname === "/api/v1/teacher/knowledge-nodes";

test("关闭审核标签后，从我的题库页面入口继续剩余草稿，刷新与查看全部仍可用", async ({ page, context }) => {
  await login(page);
  const response = await page.request.get(`/api/v1/teacher/question-import-jobs/${fixture!.jobId}`);
  expect(response.status()).toBe(200);
  const batch = await response.json();
  const firstDraft = batch.items.find((item: { questionStatus: string }) => item.questionStatus === "draft");
  expect(batch.draftCount).toBeGreaterThan(0);
  let writes = 0;
  context.on("request", (request) => {
    if (["POST", "PUT", "PATCH", "DELETE"].includes(request.method())
      && /\/api\/v1\/teacher\/(?:questions|question-import-jobs|media)/.test(new URL(request.url()).pathname)) writes++;
  });
  const earlier = await context.newPage();
  await earlier.goto(`/live/teacher/questions/imports/${fixture!.jobId}`);
  await expect(earlier.getByTestId("import-review-summary").locator("article[data-import-key]")).toHaveCount(batch.questionCount);
  await earlier.close();
  const reopened = await context.newPage();
  try {
    await reopened.goto("/live/teacher/workbench");
    await expect(reopened.getByTestId("live-identity")).toBeVisible();
    const navigation = reopened.getByRole("navigation", { name: "真实服务导航", exact: true });
    await expect(navigation.getByRole("link", { name: "导入校对", exact: true })).toHaveCount(0);
    await navigation.getByRole("link", { name: "我的题库", exact: true }).click();
    await expect(reopened.getByRole("heading", { name: "我的题库", exact: true })).toBeVisible();
    const importEntry = reopened.getByRole("main").getByRole("link", { name: "导入校对", exact: true });
    await expect(importEntry).toHaveAttribute("href", "/live/teacher/questions/imports");
    await importEntry.getByRole("button", { name: "导入校对", exact: true }).click();
    await expect(reopened.getByRole("heading", { name: "导入与知识点匹配", exact: true })).toBeVisible();
    await expect(reopened.getByRole("link", { name: "继续校对", exact: true })).toHaveAttribute("href", `/live/teacher/questions/imports/${fixture!.jobId}?reviewView=draft`);
    await expect(reopened.getByRole("link", { name: "查看全部", exact: true })).toHaveAttribute("href", `/live/teacher/questions/imports/${fixture!.jobId}`);
    await reopened.getByRole("link", { name: "继续校对", exact: true }).click();
    const summary = reopened.getByTestId("import-review-summary");
    await expect(summary.locator("article[data-import-key]")).toHaveCount(batch.draftCount);
    await expect(card(reopened, fixture!.items.active)).toHaveCount(0);
    await expect(summary.locator("article[data-import-key]").first()).toHaveAttribute("data-import-key", firstDraft.importKey);
    expect(new URL(reopened.url()).searchParams.get("reviewView")).toBe("draft");
    await reopened.reload();
    await expect(reopened.getByRole("heading", { name: "导入批次校对", exact: true })).toBeVisible();
    await expect(summary.locator("article[data-import-key]")).toHaveCount(batch.draftCount);
    await expect(card(reopened, fixture!.items.active)).toHaveCount(0);
    await reopened.getByRole("link", { name: "← 导入批次", exact: true }).click();
    await reopened.getByRole("link", { name: "查看全部", exact: true }).click();
    await expect(summary.locator("article[data-import-key]")).toHaveCount(batch.questionCount);
    await expect(card(reopened, fixture!.items.active).getByRole("button", { name: "已确认", exact: true })).toBeDisabled();
    await reopened.screenshot({ path: "test-results/import-review-reentry.png", animations: "disabled" });
    expect(writes).toBe(0);
  } finally { await reopened.close(); }
});

test("匹配暂停时不自动轮询，手动重读恢复后后台刷新不扰动校对位置", async ({ page }) => {
  await login(page);
  const target = fixture!.items.failed;
  const jobPath = `/api/v1/teacher/question-import-jobs/${fixture!.jobId}`;
  const response = await page.request.get(jobPath);
  expect(response.ok()).toBe(true);
  const batch = await response.json() as ImportJob;
  const completedItems = batch.items.map(item => item.status === "failed" ? { ...item, status: "matched" as const, error: null } : item);
  const completed: ImportJob = { ...batch, status: "completed", matchingAvailable: true, error: null,
    failedCount: 0, matchedCount: completedItems.filter(item => item.status === "matched").length, items: completedItems };
  const pending = (status: "queued" | "running", matchingAvailable: boolean): ImportJob => ({
    ...completed, status, matchingAvailable, matchedCount: completed.matchedCount - 1,
    items: completed.items.map(item => item.importKey === target.importKey ? { ...item, status } : item),
  });

  let reads = 0, releasePoll!: () => void;
  const heldPoll = new Promise<void>(resolve => { releasePoll = resolve; });
  await page.route(url => url.pathname === jobPath, async route => {
    if (route.request().method() !== "GET") return route.continue();
    const current = ++reads;
    if (current === 3) await heldPoll;
    await route.fulfill({ json: current === 1 ? pending("queued", false) : current === 2 ? pending("running", true) : completed });
  });

  try {
    await page.goto(`/live/teacher/questions/imports/${fixture!.jobId}`);
    const header = page.locator(".page-heading"), current = card(page, target);
    const refresh = header.getByRole("button", { name: "刷新进度", exact: true });
    await expect(header.getByText("匹配暂停", { exact: true })).toBeVisible();
    await expect(current.getByText("匹配暂停", { exact: true })).toBeVisible();
    await expect(page.waitForRequest(request => request.method() === "GET" && new URL(request.url()).pathname === jobPath, { timeout: 3_000 }))
      .rejects.toThrow(/Timeout/);
    expect(reads).toBe(1);
    await expect(refresh).toBeEnabled();
    const refreshWidth = (await refresh.boundingBox())!.width;

    // Load the preceding card's images first so their size does not affect the measured position.
    const imageCard = card(page, fixture!.items.image);
    await imageCard.locator(".review-question .question-image").last().scrollIntoViewIfNeeded();
    const images = imageCard.locator(".review-question img");
    await expect(images).toHaveCount(2);
    await expect.poll(() => images.evaluateAll(nodes => nodes.every(node => (node as HTMLImageElement).complete && (node as HTMLImageElement).naturalWidth > 0)))
      .toBe(true);

    await refresh.click();
    await expect(header.getByText("匹配中", { exact: true })).toBeVisible();
    await expect(current.getByText("匹配中", { exact: true })).toBeVisible();
    const heading = current.locator(".review-card-heading");
    await heading.evaluate(element => element.scrollIntoView({ block: "center", behavior: "instant" }));
    const scroll = await page.evaluate(() => window.scrollY);
    const top = (await heading.boundingBox())!.y;
    expect(scroll).toBeGreaterThan(0);

    await expect.poll(() => reads).toBe(3);
    await expect(refresh).not.toHaveClass(/\bis-loading\b/);
    expect((await refresh.boundingBox())!.width).toBeCloseTo(refreshWidth, 0);
    await expect(heading).toBeInViewport();
    expect(Math.abs((await heading.boundingBox())!.y - top)).toBeLessThanOrEqual(2);
    expect(Math.abs(await page.evaluate(() => window.scrollY) - scroll)).toBeLessThanOrEqual(2);

    releasePoll();
    await expect(header.getByText("匹配完成", { exact: true })).toBeVisible();
    await expect(current.getByText("已完成匹配", { exact: true })).toBeVisible();
    expect(Math.abs(await page.evaluate(() => window.scrollY) - scroll)).toBeLessThanOrEqual(2);
  } finally { releasePoll(); }
});

test("匿名直接打开批次或审核深链，登录后恢复原批次筛选与展开位置", async ({ browser }) => {
  const baseURL = process.env.QINGJUAN_E2E_BASE_URL || "http://127.0.0.1:5180";
  const targets: { path: string; query: Record<string, string> }[] = [
    { path: "/live/teacher/questions/imports", query: { page: "1", pageSize: "20", bookId: fixture!.bookId, status: "partially_failed" } },
    { path: `/live/teacher/questions/imports/${fixture!.jobId}`, query: { reviewView: "draft", reviewSearch: fixture!.items.image.title, reviewItem: fixture!.items.image.importKey } },
  ];
  for (const target of targets) {
    const independent = await browser.newContext({ baseURL });
    try {
      const returning = await independent.newPage();
      const destination = `${target.path}?${new URLSearchParams(target.query)}`;
      await returning.goto(destination);
      await expect(returning.getByRole("heading", { name: "登录青卷", exact: true })).toBeVisible();
      const remembered = new URL(returning.url()).searchParams.get("returnTo");
      expect(remembered).not.toBeNull();
      expect(new URL(remembered!, baseURL).pathname).toBe(target.path);
      await submitLogin(returning);
      await expect(returning).toHaveURL((url) => url.pathname === target.path);
      for (const [key, value] of Object.entries(target.query)) expect(new URL(returning.url()).searchParams.get(key)).toBe(value);
      if ("reviewItem" in target.query) {
        await expect(returning.getByTestId("import-review-summary").locator("article[data-import-key]")).toHaveCount(1);
        await expect(card(returning, fixture!.items.image).getByTestId("import-review-detail")).toBeVisible();
        await expect(returning.getByLabel("审核题目搜索", { exact: true })).toHaveValue(fixture!.items.image.title);
      } else {
        await expect(returning.getByRole("heading", { name: "导入与知识点匹配", exact: true })).toBeVisible();
        await expect(returning.getByRole("link", { name: "继续校对", exact: true })).toBeVisible();
      }
      // The same safe target also works when the Cookie is already authenticated.
      await returning.goto(`/live/login?returnTo=${encodeURIComponent(destination)}`);
      await expect(returning).toHaveURL((url) => url.pathname === target.path);
      for (const [key, value] of Object.entries(target.query)) expect(new URL(returning.url()).searchParams.get(key)).toBe(value);
    } finally { await independent.close(); }
  }
});

test("登录返回地址不能跳转外站，学生登录不能恢复教师审核页", async ({ browser }) => {
  const student = { login: process.env.QINGJUAN_E2E_STUDENT_LOGIN, password: process.env.QINGJUAN_E2E_STUDENT_PASSWORD };
  test.skip(!student.login || !student.password, "学生权限回归需要隔离学生凭据");
  const baseURL = process.env.QINGJUAN_E2E_BASE_URL || "http://127.0.0.1:5180";
  const cases = [
    { account: credentials, target: "https://example.invalid/steal", expected: "/live/teacher/workbench" },
    { account: student, target: `/live/teacher/questions/imports/${fixture!.jobId}?reviewView=draft`, expected: "/live/student/tasks" },
  ];
  for (const item of cases) {
    const independent = await browser.newContext({ baseURL });
    try {
      const returning = await independent.newPage();
      await returning.goto(`/live/login?returnTo=${encodeURIComponent(item.target)}`);
      await submitLogin(returning, item.account);
      await expect(returning).toHaveURL((url) => url.pathname === item.expected && url.origin === new URL(baseURL).origin);
      await expect(returning.getByTestId("import-review-summary")).toHaveCount(0);
      if (item.account === student) await expect(returning.getByRole("link", { name: "导入校对", exact: true })).toHaveCount(0);
    } finally { await independent.close(); }
  }
});

test("未知地址可以原址刷新或返回真实入口", async ({ page }) => {
  await login(page);
  await page.goto("/old-location/extra");
  await expect(page.getByRole("heading", { name: "这个页面暂时找不到", exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: "返回演示入口", exact: true })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "返回真实服务", exact: true })).toHaveAttribute("href", "/live/login");
  const missing = "/live/teacher/questions/imports/old-location/extra";
  await page.goto(missing);
  await expect(page.getByRole("heading", { name: "这个页面暂时找不到", exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: "返回演示入口", exact: true })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "返回真实服务", exact: true })).toHaveAttribute("href", "/live/login");
  const reloaded = page.waitForEvent("load");
  await page.getByRole("button", { name: "重新加载此地址", exact: true }).click();
  await reloaded;
  await expect(page).toHaveURL((url) => url.pathname === missing);
  await expect(page.getByRole("heading", { name: "这个页面暂时找不到", exact: true })).toBeVisible();
  await page.getByRole("link", { name: "返回真实服务", exact: true }).click();
  await expect(page).toHaveURL(/\/live\/teacher\/workbench$/);
  const navigation = page.getByRole("navigation", { name: "真实服务导航", exact: true });
  await expect(navigation.getByRole("link", { name: "我的题库", exact: true })).toBeVisible();
  await expect(navigation.getByRole("link", { name: "导入校对", exact: true })).toHaveCount(0);
});

test("默认连续展示完整题面选项答案和知识点，每题一个确认主操作，筛选更改位置可恢复", async ({ page }) => {
  let mediaReads = 0, catalogReads = 0;
  page.on("request", (request) => {
    if (mediaRequest(request.url())) mediaReads++;
    if (knowledgeCatalogRequest(request.url())) catalogReads++;
  });
  await open(page);
  const summary = page.getByTestId("import-review-summary"), fresh = card(page, fixture!.items.fresh);
  await expect(summary.locator("article[data-import-key]")).toHaveCount(6);
  await expect(summary.locator("table")).toHaveCount(0);
  await expect(fresh.getByText(fixture!.items.fresh.title, { exact: true })).toBeVisible();
  await expect(fresh.locator(".preview-option")).toHaveCount(2);
  await expect(fresh.getByText("只凭印象，不保留记录。", { exact: true })).toBeVisible();
  await expect(fresh.getByRole("heading", { name: "参考答案", exact: true })).toBeVisible();
  await expect(fresh.locator(".reference-panel p").first()).toHaveText("A");
  await expect(fresh.locator(".review-decision").getByText(fixture!.points[0]!.name, { exact: true })).toBeVisible();
  const selector = fresh.getByRole("combobox", { name: "题目知识点", exact: true });
  await expect(selector).toBeVisible();
  await expect(fresh.locator(".review-knowledge-edit")).toContainText(fixture!.points[0]!.name);
  await expect(card(page, fixture!.items.active).getByRole("combobox", { name: "题目知识点", exact: true })).toHaveCount(0);
  expect(catalogReads).toBe(0);
  await expect(fresh.locator(".el-button--primary")).toHaveCount(1);
  await expect(fresh.getByRole("button", { name: "确认此题", exact: true })).toBeEnabled();
  await expect(fresh.getByRole("link", { name: "编辑题目", exact: true })).toHaveCount(0);
  await expect(summary.getByTestId("import-review-detail")).toHaveCount(0);
  await expect(fresh.getByRole("button", { name: /采用/ })).toHaveCount(0);
  await expect(page.locator(".review-dirty-notice")).toHaveCount(0);
  await expect(summary.getByText(fixture!.longWarning, { exact: true })).toHaveCount(0);
  for (const [width, height] of [[1024, 800], [1280, 720], [1440, 900], [1920, 1080]]) {
    await page.setViewportSize({ width: width!, height: height! });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    const knowledge = (await fresh.locator(".review-knowledge-edit").boundingBox())!;
    const decision = (await fresh.locator(".review-decision").boundingBox())!;
    expect(knowledge.y + knowledge.height).toBeLessThan(decision.y);
    await page.screenshot({ path: `test-results/import-review-cards-${width}.png`, animations: "disabled" });
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  const image = card(page, fixture!.items.image);
  await expect(image.locator(".review-decision").getByText("待核对", { exact: true })).toBeVisible();
  await expect(image.getByRole("button", { name: "采用建议", exact: true })).toBeEnabled();
  await expect(image.getByRole("button", { name: "确认此题", exact: true })).toBeDisabled();
  await image.scrollIntoViewIfNeeded();
  await expect.poll(() => mediaReads).toBeGreaterThan(0);
  await expect.poll(() => image.locator(".real-question-preview img").evaluateAll((images) => images.length === 2
    && images.every((node) => (node as HTMLImageElement).complete && (node as HTMLImageElement).naturalWidth > 0))).toBe(true);
  // The options and images are visible before opening any editing controls.
  await expect(image.getByTestId("import-review-detail")).toHaveCount(0);
  await expect(image.locator(".preview-option").first().getByText("只改变研究因素，其他条件保持相同。", { exact: true })).toBeVisible();
  await expand(page, fixture!.items.image);
  const detail = image.getByTestId("import-review-detail");
  await expect(detail.getByText(fixture!.longWarning, { exact: true })).toBeHidden();
  await detail.locator("details.review-warnings summary").click();
  await expect(detail.getByText(fixture!.longWarning, { exact: true })).toBeVisible();
  await page.screenshot({ path: "test-results/import-review-inline-correction.png", animations: "disabled" });
  expect(new URL(page.url()).searchParams.get("reviewItem")).toBe(fixture!.items.image.importKey);
  await page.getByRole("radiogroup", { name: "审核范围", exact: true }).getByText(/^有疑点/).click();
  await expect(fresh).toHaveCount(0);
  await page.getByLabel("审核题目搜索", { exact: true }).fill(fixture!.items.image.title);
  await page.getByRole("button", { name: "搜索", exact: true }).click();
  await expect(summary.locator("article[data-import-key]")).toHaveCount(1);
  await page.reload();
  await expect(page.getByLabel("审核题目搜索", { exact: true })).toHaveValue(fixture!.items.image.title);
  await expect(image.getByTestId("import-review-detail")).toBeVisible();
  expect(new URL(page.url()).searchParams.get("reviewView")).toBe("attention");
  expect(new URL(page.url()).searchParams.get("reviewItem")).toBe(fixture!.items.image.importKey);
});

test("默认填入推荐但不写库不提示未保存，离开返回后单击确认仍保存同题且不追加AI任务", async ({ page }) => {
  await open(page);
  const item = fixture!.items.fresh;
  let aiWrites = 0, questionWrites = 0;
  page.on("request", (request) => {
    if (request.method() === "POST" && new URL(request.url()).pathname.includes("question-import-jobs")) aiWrites++;
    if (["PUT", "PATCH"].includes(request.method()) && new URL(request.url()).pathname.includes(`/teacher/questions/${item.questionId}`)) questionWrites++;
  });
  await expect(card(page, item).locator(".knowledge-selector .el-select")).toContainText(fixture!.points[0]!.name);
  await expect(card(page, item).getByRole("button", { name: /采用/ })).toHaveCount(0);
  await expect(page.locator(".review-dirty-notice")).toHaveCount(0);
  expect((await record(page, item)).content.knowledgePointIds).toEqual([]);
  await page.getByRole("link", { name: "← 导入批次", exact: true }).click();
  await expect(page).toHaveURL(/\/live\/teacher\/questions\/imports$/);
  await expect(page.getByRole("dialog", { name: "还有未保存的修改", exact: true })).toHaveCount(0);
  expect(questionWrites).toBe(0);
  await page.goto(`/live/teacher/questions/imports/${fixture!.jobId}`);
  await expect(card(page, item).getByRole("button", { name: "确认此题", exact: true })).toBeEnabled();
  const saved = page.waitForResponse((response) => response.request().method() === "PUT"
    && new URL(response.url()).pathname === `/api/v1/teacher/questions/${item.questionId}`);
  const activated = page.waitForResponse((response) => response.request().method() === "PATCH"
    && new URL(response.url()).pathname === `/api/v1/teacher/questions/${item.questionId}/status`);
  await card(page, item).getByRole("button", { name: "确认此题", exact: true }).click();
  expect((await saved).status()).toBe(200);
  expect((await activated).status()).toBe(200);
  await expect(card(page, item).getByRole("button", { name: "已确认", exact: true })).toBeDisabled();
  await expect(card(page, item).getByText(item.title, { exact: true })).toBeVisible();
  expect(new URL(page.url()).pathname).toBe(`/live/teacher/questions/imports/${fixture!.jobId}`);
  const question = await record(page, item);
  expect(question.id).toBe(item.questionId);
  expect(question.status).toBe("active");
  expect(question.content.knowledgePointIds).toEqual([fixture!.points[0]!.id]);
  expect(aiWrites).toBe(0);
  expect(questionWrites).toBe(2);
});

test("需要更改时原位修正题干选项答案分值和知识点，再一次确认保存同一道题", async ({ page }) => {
  await open(page);
  const item = fixture!.items.empty, changedStem = "校对后的完整题干：下列哪项属于如实记录测量结果？";
  await expand(page, item);
  const detail = card(page, item).getByTestId("import-review-detail");
  await detail.getByRole("textbox", { name: "题干文字 1", exact: true }).fill(changedStem);
  await detail.getByRole("textbox", { name: "题目默认分值", exact: true }).fill("4.5");
  await detail.getByRole("textbox", { name: "选项A文字 1", exact: true }).fill("保留测量数值、单位和测量条件。");
  const answers = detail.getByRole("group", { name: "多选参考答案", exact: true });
  for (const [letter, checked] of [["A", true], ["B", false]] as const) {
    const checkbox = answers.getByRole("checkbox", { name: letter, exact: true });
    if (await checkbox.isChecked() !== checked) await answers.locator("label.el-checkbox").filter({ hasText: new RegExp(`^${letter}$`) }).click();
    await expect(checkbox).toBeChecked({ checked });
  }
  await setKnowledgeNode(page, fixture!.points[2]!, true, "题目知识点", card(page, item));
  await card(page, item).getByRole("button", { name: "确认此题", exact: true }).click();
  await expect(card(page, item).getByRole("button", { name: "已确认", exact: true })).toBeDisabled();
  const question = await record(page, item);
  expect(question.id).toBe(item.questionId);
  expect(question.status).toBe("active");
  expect(question.defaultScore).toBe(4.5);
  expect(question.content.stem[0].text).toBe(changedStem);
  expect(question.content.options[0].content[0].text).toBe("保留测量数值、单位和测量条件。");
  expect(question.content.referenceAnswer).toEqual(["A"]);
  expect(question.content.knowledgePointIds).toEqual([fixture!.points[2]!.id]);
  await page.reload();
  await expect(card(page, item).getByText(changedStem, { exact: true })).toBeVisible();
  await expect(card(page, item).getByRole("button", { name: "已确认", exact: true })).toBeDisabled();
});

test("失败题可直接手选后确认，切题复用目录，过期推荐不能静默采用", async ({ page }) => {
  await open(page);
  let catalogReads = 0;
  page.on("request", (request) => { if (knowledgeCatalogRequest(request.url())) catalogReads++; });
  const failed = fixture!.items.failed;
  await page.getByRole("radiogroup", { name: "审核范围", exact: true }).getByText(/^失败/).click();
  await expect(card(page, failed).getByTestId("import-review-detail")).toHaveCount(0);
  await setKnowledgeNode(page, fixture!.points[0]!, true, "题目知识点", card(page, failed));
  await expect(card(page, failed).getByRole("button", { name: "确认此题", exact: true })).toBeEnabled();
  await card(page, failed).getByRole("button", { name: "确认此题", exact: true }).click();
  await expect(card(page, failed)).toHaveCount(0);
  await page.getByRole("radiogroup", { name: "审核范围", exact: true }).getByText(/^全部/).click();
  await expect(card(page, failed).getByRole("button", { name: "已确认", exact: true })).toBeDisabled();
  const stale = fixture!.items.stale;
  await expect(card(page, stale).getByText("建议过期", { exact: true })).toBeVisible();
  await expect(card(page, stale).getByRole("button", { name: "确认此题", exact: true })).toBeDisabled();
  await expand(page, stale);
  await expect(card(page, stale).getByTestId("import-review-detail").getByRole("button", { name: /采用/ })).toHaveCount(0);
  const staleSelector = card(page, stale).getByRole("combobox", { name: "题目知识点", exact: true });
  await staleSelector.fill(fixture!.points[1]!.name);
  await expect(knowledgeNodeRow(page, fixture!.points[1]!.id).getByRole("checkbox")).not.toBeChecked();
  await staleSelector.press("Escape");
  if (await staleSelector.getAttribute("aria-expanded") === "true") await staleSelector.press("Escape");
  expect(catalogReads).toBe(1);
});

test("题面更正沿用可见知识点，收起刷新保留输入，保存冲突不覆盖也不重复提交", async ({ page }) => {
  await open(page);
  const item = fixture!.items.image, before = await record(page, item), changedStem = "图文题人工校对：请比较图中的两种实验记录。";
  await expand(page, item);
  const detail = card(page, item).getByTestId("import-review-detail");
  await detail.getByRole("textbox", { name: "题干文字 1", exact: true }).fill(changedStem);
  await expect(detail.getByRole("button", { name: /采用/ })).toHaveCount(0);
  await expect(card(page, item).getByRole("button", { name: "确认此题", exact: true })).toBeDisabled();
  await setKnowledgeNode(page, fixture!.points[1]!, true, "题目知识点", card(page, item));
  await expect(card(page, item).getByRole("button", { name: "确认此题", exact: true })).toBeEnabled();
  await card(page, item).locator("details.review-correction > summary").click();
  const refreshed = page.waitForResponse((response) => response.request().method() === "GET"
    && new URL(response.url()).pathname === `/api/v1/teacher/question-import-jobs/${fixture!.jobId}`);
  await page.getByRole("button", { name: "刷新进度", exact: true }).click();
  await refreshed;
  await expand(page, item);
  await expect(detail.getByRole("textbox", { name: "题干文字 1", exact: true })).toHaveValue(changedStem);
  let saves = 0;
  await page.route((url) => url.pathname === `/api/v1/teacher/questions/${item.questionId}`, async (route) => {
    if (route.request().method() !== "PUT") return route.continue();
    saves++;
    expect(route.request().postDataJSON().expectedUpdatedAt).toBe(before.updatedAt);
    await route.fulfill({ status: 409, json: {
      error: { code: "UPDATE_CONFLICT", message: "另一窗口已修改题目" }, traceId: "cards-conflict",
    } });
  });
  await detail.getByRole("button", { name: "保存草稿", exact: true }).click();
  await expect(card(page, item).getByRole("alert").filter({ hasText: "资料已被其他操作更新" }).first()).toBeVisible();
  await expect(detail.getByRole("textbox", { name: "题干文字 1", exact: true })).toHaveValue(changedStem);
  await expect(card(page, item).getByRole("button", { name: "确认此题", exact: true })).toBeDisabled();
  expect(saves).toBe(1);
});


test("选择内联配图期间遇到会话核验时保留本地图片，核验完成前禁止上传和确认", async ({ page }) => {
  await open(page);
  const item = fixture!.items.image;
  const figure = card(page, item);
  await expect(figure.getByRole("button", { name: "确认此题", exact: true })).toBeDisabled();
  await figure.getByRole("button", { name: "采用建议", exact: true }).click();
  await expect(figure.getByRole("button", { name: "确认此题", exact: true })).toBeEnabled();
  await expand(page, item);
  const current = card(page, item), detail = current.getByTestId("import-review-detail");
  const stem = detail.locator('.question-form > .el-card[data-quality-field="stem"]');
  const originalBlocks = await stem.locator(".block-editor-row").count();
  const encoded = await page.evaluate(() => {
    const canvas = document.createElement("canvas"); canvas.width = 4; canvas.height = 4;
    const context = canvas.getContext("2d")!; context.fillStyle = "#0f766e"; context.fillRect(0, 0, 4, 4);
    return canvas.toDataURL("image/png").split(",")[1]!;
  });
  const file = { name: "inline-session-check.png", mimeType: "image/png", buffer: Buffer.from(encoded, "base64") };
  let writes = 0;
  page.on("request", (request) => {
    const url = new URL(request.url());
    if ((request.method() === "POST" && url.pathname === "/api/v1/teacher/media")
      || (["PUT", "PATCH"].includes(request.method()) && url.pathname.startsWith(`/api/v1/teacher/questions/${item.questionId}`))) writes++;
  });
  const choosing = page.waitForEvent("filechooser");
  await stem.getByRole("button", { name: "添加图片", exact: true }).click();
  const chooser = await choosing;
  let release!: () => void;
  const held = new Promise<void>((resolve) => { release = resolve; });
  const isMe = (url: URL) => url.pathname === "/api/v1/me";
  await page.route(isMe, async (route) => { await held; await route.continue(); });
  try {
    const started = page.waitForRequest((request) => isMe(new URL(request.url())));
    await requestSessionCheck(page);
    await started;
    await expect(page.getByText("正在重新确认登录状态…", { exact: true })).toBeVisible();
    await chooser.setFiles(file);
    // The workspace remains mounted under its verification cover. File selection
    // is local; receiving an already-open chooser must not depend on /me finishing.
    await expect(stem.locator(".block-editor-row")).toHaveCount(originalBlocks + 1);
    await expect(stem.locator(".asset-status").last()).toContainText("待上传");
    await expect(current.getByRole("button", { name: "确认此题", exact: true, includeHidden: true })).toBeDisabled();
    await expect(detail.getByRole("button", { name: "保存草稿", exact: true, includeHidden: true })).toBeDisabled();
    expect(writes).toBe(0);
  } finally { release(); }
  await expect(page.getByText("正在重新确认登录状态…", { exact: true })).toHaveCount(0);
  await page.unroute(isMe);
  await expect(stem.locator(".block-editor-row")).toHaveCount(originalBlocks + 1);
  await expect(stem.locator(".asset-status").last()).toContainText("待上传");
  await expect.poll(() => stem.locator(".block-editor-row").last().locator("img").evaluateAll((images) => images.length === 1
    && images.every((node) => (node as HTMLImageElement).complete && (node as HTMLImageElement).naturalWidth === 4))).toBe(true);
  await expect(current.getByRole("button", { name: "确认此题", exact: true })).toBeEnabled();
  expect(writes).toBe(0);
});

async function expectBelowLiveHeader(page: Page, target: ReturnType<typeof card>) {
  await expect(target).toBeVisible();
  await expect.poll(() => target.evaluate((element) => {
    const bounds = element.getBoundingClientRect();
    const headerBottom = document.querySelector(".live-topbar")?.getBoundingClientRect().bottom ?? 0;
    return bounds.top >= headerBottom - 2 && bounds.bottom <= innerHeight - 4;
  })).toBe(true);
}

test("展开与收起长更正区保持当前题，切换展开题不会落到后续题目", async ({ page }) => {
  await open(page, "?reviewView=draft");
  const item = fixture!.items.image, other = fixture!.items.stale;
  const current = card(page, item), summary = current.locator("details.review-correction > summary");
  for (const [width, height] of [[1280, 720], [1440, 900], [1920, 1080]]) {
    await page.setViewportSize({ width: width!, height: height! });
    await expand(page, item);
    await expectBelowLiveHeader(page, summary);
    const detail = current.getByTestId("import-review-detail");
    await detail.getByRole("textbox", { name: "题目评分说明", exact: true }).fill(`滚动校对回归 ${width}：未保存的说明。`);
    const save = detail.getByRole("button", { name: "保存草稿", exact: true });
    await save.scrollIntoViewIfNeeded();
    expect(await detail.evaluate((element) => element.getBoundingClientRect().height > innerHeight)).toBe(true);
    await summary.click();
    await expect(detail).toHaveCount(0);
    await expectBelowLiveHeader(page, current.locator(".review-card-heading"));
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  await expand(page, item);
  await current.getByTestId("import-review-detail").getByRole("button", { name: "保存草稿", exact: true }).scrollIntoViewIfNeeded();
  await expand(page, other);
  await expect(current.getByTestId("import-review-detail")).toHaveCount(0);
  await expectBelowLiveHeader(page, card(page, other).locator("details.review-correction > summary"));
  await expand(page, item);
  await expectBelowLiveHeader(page, summary);
  await expect(current.getByTestId("import-review-detail").getByRole("textbox", { name: "题目评分说明", exact: true })).toHaveValue("滚动校对回归 1920：未保存的说明。");
});

test("深处保存失败保留更正区，保存成功收起并返回同一道题题头", async ({ page }) => {
  await open(page, "?reviewView=draft");
  const item = fixture!.items.image, current = card(page, item);
  await expand(page, item);
  const detail = current.getByTestId("import-review-detail");
  const rubric = "已保存的滚动回归说明：当前题头应保持可见。";
  await detail.getByRole("textbox", { name: "题目评分说明", exact: true }).fill(rubric);
  let rejectOnce = true;
  const target = (url: URL) => url.pathname === `/api/v1/teacher/questions/${item.questionId}`;
  await page.route(target, async (route) => {
    if (route.request().method() === "PUT" && rejectOnce) {
      rejectOnce = false;
      await route.fulfill({ status: 422, json: { error: { code: "INVALID_QUESTION", message: "隔离校验失败，保留输入。" }, traceId: "scroll-save-validation" } });
    } else await route.continue();
  });
  const save = detail.getByRole("button", { name: "保存草稿", exact: true });
  await save.scrollIntoViewIfNeeded();
  const rejected = page.waitForResponse((response) => response.request().method() === "PUT" && target(new URL(response.url())));
  await save.click();
  expect((await rejected).status()).toBe(422);
  await expect(detail).toBeVisible();
  await expect(detail.getByRole("textbox", { name: "题目评分说明", exact: true })).toHaveValue(rubric);
  await expect(save).toBeInViewport();
  await expect(current.locator("details.review-correction")).toHaveAttribute("open", "");
  const saved = page.waitForResponse((response) => response.request().method() === "PUT" && target(new URL(response.url())));
  await save.click();
  expect((await saved).status()).toBe(200);
  await expect(detail).toHaveCount(0);
  await expectBelowLiveHeader(page, current.locator(".review-card-heading"));
  expect((await record(page, item)).content.rubric).toBe(rubric);
  expect((await record(page, item)).status).toBe("draft");
});

test("待校对题确认移出队列后，下一道未确认题停在顶栏下方", async ({ page }) => {
  await open(page, "?reviewView=draft");
  const response = await page.request.get(`/api/v1/teacher/question-import-jobs/${fixture!.jobId}`);
  expect(response.status()).toBe(200);
  const batch = await response.json();
  const remaining = batch.items.filter((item: { questionStatus: string }) => item.questionStatus === "draft");
  const item = fixture!.items.image;
  const index = remaining.findIndex((entry: { importKey: string }) => entry.importKey === item.importKey);
  expect(index).toBeGreaterThanOrEqual(0);
  const next = remaining[index + 1] ?? remaining[index - 1];
  expect(next).toBeTruthy();
  await setKnowledgeNode(page, fixture!.points[1]!, true, "题目知识点", card(page, item));
  await expand(page, item);
  const current = card(page, item);
  await current.getByTestId("import-review-detail").getByRole("button", { name: "保存草稿", exact: true }).scrollIntoViewIfNeeded();
  await current.getByRole("button", { name: "确认此题", exact: true }).click();
  await expect(current).toHaveCount(0);
  const following = page.locator(`article[data-import-key="${next.importKey}"]`);
  await expectBelowLiveHeader(page, following.locator(".review-card-heading"));
  await expect(page.getByTestId("import-review-summary").locator("article[data-import-key]")).toHaveCount(remaining.length - 1);
});
