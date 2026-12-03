import { requestSessionCheck } from "./session-sync";
import { test, expect, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import type { TaskResultsPage } from "../src/live/analytics/types";

mkdirSync("artifacts/task-analysis", { recursive: true });

const baseURL = process.env.QINGJUAN_E2E_BASE_URL || "http://127.0.0.1:5180";
const raw = process.env.QINGJUAN_E2E_ANALYTICS_FIXTURE;
const fixture = raw ? JSON.parse(raw) : {};
const teacher = { login: process.env.QINGJUAN_E2E_TEACHER_A_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_A_PASSWORD };
const otherTeacher = { login: process.env.QINGJUAN_E2E_TEACHER_B_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_B_PASSWORD };
const student = { login: process.env.QINGJUAN_E2E_STUDENT_LOGIN, password: process.env.QINGJUAN_E2E_STUDENT_PASSWORD };
test.skip(process.env.QINGJUAN_E2E_DISPOSABLE !== "1" || !raw || ![teacher, otherTeacher, student].every(c => c.login && c.password), "单次分析只使用临时数据库和媒体目录");
test.setTimeout(90_000);

const analysisPath = (query: Record<string, string> = {}, taskId = fixture.taskId) => `/live/teacher/tasks/${taskId}/analysis?${new URLSearchParams(query)}`;
const matrixPath = (query: Record<string, string> = {}, taskId = fixture.taskId) =>
  analysisPath({ view: "matrix", matrixDisplay: "table", ...query }, taskId);
const api = (suffix: string) => `/api/v1/teacher/tasks/${fixture.taskId}/${suffix}`;
function requestedResults<T extends { items: unknown[]; page: number; pageSize: number }>(results: T, requestUrl: string) {
  const query = new URL(requestUrl).searchParams;
  const page = Number(query.get("page") ?? 1);
  const pageSize = Number(query.get("pageSize") ?? 20);
  const first = (page - 1) * pageSize;
  return { ...results, page, pageSize, items: results.items.slice(first, first + pageSize) };
}
async function login(page: Page, credentials = teacher) {
  await page.goto("/live/login");
  await page.getByLabel("账号", { exact: true }).fill(credentials.login!);
  await page.getByLabel("密码", { exact: true }).fill(credentials.password!);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page.getByTestId("live-identity")).toBeVisible();
}
async function read(page: Page, suffix: string) {
  const response = await page.request.get(api(suffix));
  expect(response.status()).toBe(200);
  return response.json();
}
async function headers(page: Page) {
  const response = await page.request.get("/api/v1/me");
  expect(response.status()).toBe(200);
  return { Origin: baseURL, Referer: baseURL + analysisPath(), "X-CSRF-Token": (await response.json()).csrfToken };
}
async function grade(page: Page, answerId: string, score: number) {
  const answer = await read(page, `answers/${answerId}`);
  const response = await page.request.put(api(`answers/${answerId}/grade`), { headers: await headers(page), data: { score, comment: "单次分析隔离验收", expectedVersion: answer.version } });
  expect(response.status()).toBe(200);
}
async function collapsed(page: Page, compact: boolean) {
  const toggle = page.getByTestId("live-sidebar-toggle");
  if (await toggle.getAttribute("aria-expanded") !== String(!compact)) await toggle.click();
  await expect(toggle).toHaveAttribute("aria-expanded", String(!compact));
  await expect.poll(async () => Math.round((await page.getByTestId("live-sidebar").boundingBox())?.width || 0)).toBe(compact ? 72 : 224);
}

test("任务分析在同一页按顺序显示区间分布、逐题表现和成绩明细", async ({ page }) => {
  await login(page);
  await page.goto(`/live/teacher/tasks/${fixture.taskId}/overview`);
  const tabs = page.getByRole("navigation", { name: "本次任务页面" });
  await expect(tabs.getByRole("link")).toHaveCount(4);
  await tabs.getByRole("link", { name: "分析", exact: true }).click();
  await expect(page).toHaveURL(/\/analysis/);
  await expect(page.getByRole("navigation", { name: "本次任务页面", exact: true })).toHaveCount(0);
  await expect(page.getByRole("navigation", { name: "学情分析分区", exact: true })).toHaveCount(0);
  await expect(page.getByRole("navigation", { name: "真实服务导航", exact: true }).getByRole("link", { name: "学情分析", exact: true })).toHaveAttribute("aria-current", "page");
  const stats = page.getByTestId("live-analysis-stats");
  await expect(stats).toBeVisible();
  const header = page.getByTestId("live-analysis-heading");
  const gradingEntry = header.getByRole("link", { name: "进入阅卷", exact: true });
  await expect(gradingEntry).toBeVisible();
  await expect(header.getByRole("link", { name: /^开始阅卷/ })).toHaveCount(0);
  const gradingLocation = new URL((await gradingEntry.getAttribute("href"))!, baseURL);
  expect(gradingLocation.searchParams.get("reviewStatus")).toBe("all");
  expect(gradingLocation.searchParams.get("analysisReturn")).toContain(`/live/teacher/tasks/${fixture.taskId}/analysis`);
  const data = await read(page, "analysis");
  expect(data.stats).toMatchObject({ expected: 24, submitted: 22, pending: 21, graded: 1, average: 20, max: 20, min: 20, fullScore: 25 });
  await expect(stats).toHaveText(/已交\s*22\s*\/\s*24\s*·\s*已阅\s*1\s*\/\s*22/);
  await expect(header.getByText(/^(统计概览|成绩矩阵)$/)).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "本次成绩", exact: true })).toHaveCount(0);
  expect(data.questions.map((q: any) => q.questionType)).toEqual(["single", "multiple", "judge", "blank", "essay"]);
  expect(data.questions[0]).toMatchObject({ rate: 95.45, correctRate: 95.45, unanswered: 0, optionCounts: { A: 22, B: 0 } });
  expect(data.distribution.map((band: any) => band.count)).toEqual([0, 0, 0, 0, 1]);
  const overview = page.getByTestId("live-analysis-page");
  const scores = overview.getByTestId("student-score-chart");
  const distribution = scores.getByTestId("student-score-distribution");
  const bands = distribution.getByTestId("student-score-distribution-band");
  const summary = scores.getByTestId("student-score-summary");
  await expect(bands).toHaveCount(5);
  expect(await bands.evaluateAll(elements => elements.map(element => [
    Number(element.getAttribute("data-lower-rate")), Number(element.getAttribute("data-count")),
  ]))).toEqual(data.distribution.map((band: any) => [band.lowerRate, band.count]));
  await expect(summary).toBeVisible();
  for (const label of ["平均分", "最高分", "最低分"]) {
    await expect(summary.getByText(label, { exact: true })).toBeVisible();
  }
  await expect(summary.getByText(/^80\s*分$/)).toHaveCount(3);
  const [lastBandBounds, summaryBounds] = await Promise.all([bands.last().boundingBox(), summary.boundingBox()]);
  expect(summaryBounds!.y).toBeGreaterThanOrEqual(lastBandBounds!.y + lastBandBounds!.height);
  const chart = overview.getByTestId("question-performance-chart");
  const questionHeading = overview.getByRole("heading", { name: "逐题表现", exact: true });
  const matrix = overview.getByTestId("live-analysis-matrix");
  const firstQuestion = chart.getByRole("button", { name: /^第1题/ });
  await expect(chart.getByRole("button")).toHaveCount(fixture.questionCount);
  await expect(matrix.getByTestId("matrix-student-row").first()).toBeVisible();
  const [scoresBounds, questionsBounds, matrixBounds] = await Promise.all([scores.boundingBox(), questionHeading.boundingBox(), matrix.boundingBox()]);
  expect(scoresBounds!.y + scoresBounds!.height).toBeLessThanOrEqual(questionsBounds!.y);
  expect(questionsBounds!.y).toBeLessThan(matrixBounds!.y);
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(overview.getByText("作答分布", { exact: true })).toHaveCount(0);
  await page.screenshot({ path: "artifacts/task-analysis/overview-1440.png", fullPage: true, animations: "disabled" });

  await firstQuestion.scrollIntoViewIfNeeded();
  const overviewUrl = page.url();
  const overviewScroll = await page.evaluate(() => window.scrollY);
  await firstQuestion.getByTestId("question-performance-bar").click();
  const firstDialog = page.getByRole("dialog", { name: "第1题 · 单选题", exact: true });
  await expect(firstDialog.getByRole("heading", { name: "原题", exact: true })).toBeVisible();
  await expect(firstDialog.getByRole("heading", { name: "参考答案", exact: true })).toBeVisible();
  await expect(firstDialog.getByRole("heading", { name: "作答分布", exact: true })).toBeVisible();
  await expect(firstDialog).toContainText(/客观题满分率\s*95\.45%/);
  await expect(firstDialog).toContainText(/已作答\s*22\s*人/);
  await expect(firstDialog).toContainText(/未作答\s*0\s*人/);
  const original = firstDialog.locator("section").filter({ has: page.getByRole("heading", { name: "原题", exact: true }) });
  const reference = firstDialog.locator("section").filter({ has: page.getByRole("heading", { name: "参考答案", exact: true }) });
  await expect(original).toContainText("阅卷验证第1题 · single");
  await expect(original.getByText("选项甲", { exact: true })).toBeVisible();
  await expect(original.getByText("选项乙", { exact: true })).toBeVisible();
  await expect(reference).toContainText(/A\.\s*选项甲/);
  await expect(firstDialog.getByRole("listitem")).toHaveText([/A\s*22\s*人\s*正确选项/, /^B\s*0\s*人$/]);
  const images = original.getByAltText("阅卷实验配图", { exact: true });
  await expect(images).toHaveCount(2);
  await expect.poll(() => images.evaluateAll(nodes => nodes.every(node => (node as HTMLImageElement).complete && (node as HTMLImageElement).naturalWidth > 0))).toBe(true);
  await page.screenshot({ path: "artifacts/task-analysis/question-dialog-1440.png", animations: "disabled" });

  await expect(firstDialog.getByRole("button", { name: "上一题", exact: true })).toBeDisabled();
  await firstDialog.getByRole("button", { name: "下一题", exact: true }).click();
  const secondDialog = page.getByRole("dialog", { name: "第2题 · 多选题", exact: true });
  await expect(secondDialog).toContainText("多选题按选项分别计数。");
  await expect(secondDialog.getByRole("listitem")).toHaveText([/A\s*22\s*人\s*正确选项/, /B\s*22\s*人\s*正确选项/]);
  const answersLink = secondDialog.getByRole("link", { name: "查看本题答卷", exact: true });
  const answersLocation = new URL((await answersLink.getAttribute("href"))!, baseURL);
  expect(answersLocation.pathname).toBe(`/live/teacher/tasks/${fixture.taskId}/grading`);
  expect(answersLocation.searchParams.get("mode")).toBe("question");
  expect(answersLocation.searchParams.get("paperItemId")).toBe(fixture.paperItemIds[1]);
  const returnLocation = new URL(answersLocation.searchParams.get("analysisReturn")!, baseURL);
  expect(returnLocation.pathname).toBe(new URL(overviewUrl).pathname);
  expect(returnLocation.searchParams.get("questionPage")).toBe("1");
  await secondDialog.getByRole("button", { name: "上一题", exact: true }).click();
  await firstDialog.getByRole("button", { name: "关闭此对话框", exact: true }).click();
  await expect(firstDialog).toBeHidden();
  await expect(page).toHaveURL(overviewUrl);
  await expect.poll(async () => Math.abs(await page.evaluate(() => window.scrollY) - overviewScroll)).toBeLessThanOrEqual(2);
  await expect(firstQuestion).toBeFocused();

  await firstQuestion.getByText("第1题", { exact: true }).click();
  await expect(firstDialog).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(firstDialog).toBeHidden();
  await expect(firstQuestion).toBeFocused();

  await page.goto(analysisPath({ view: "overview" }, fixture.otherTaskId));
  await expect(distribution).toBeVisible();
  await expect(bands).toHaveCount(5);
  expect(await bands.evaluateAll(elements => elements.map(element => element.getAttribute("data-count")))).toEqual(["0", "0", "0", "0", "0"]);
  await expect(summary.getByText("—", { exact: true })).toHaveCount(3);
  await expect(matrix.getByTestId("matrix-student-row").first()).toBeVisible();
  await expect(matrix.getByTestId("matrix-total-score")).toHaveCount(0);
  await page.screenshot({ path: "test-results/analysis-empty.png", fullPage: true, animations: "disabled" });
  await firstQuestion.click();
  await expect(firstDialog).toContainText("暂无评分");
  await expect(firstDialog).toContainText(/已作答\s*0\s*人/);
  await expect(firstDialog).toContainText(/未作答\s*0\s*人/);
});

test("题目人数可按需打开真实学生名单，保持班级范围和各选项独立计数", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 820 });
  await login(page);
  const chart = page.getByTestId("question-performance-chart");
  const firstDialog = page.getByRole("dialog", { name: "第1题 · 单选题", exact: true });
  const secondDialog = page.getByRole("dialog", { name: "第2题 · 多选题", exact: true });
  const list = page.getByTestId("question-respondents");
  const respondentsPath = (order: number) => api(`analysis/questions/${fixture.paperItemIds[order - 1]}/respondents`);
  const submitted = (fixture.students as { taskStudentId: string; name: string; classId: string; status: string }[])
    .filter(student => student.status === "submitted");
  let listRequests = 0;
  page.on("request", request => { if (new URL(request.url()).pathname.endsWith("/respondents")) listRequests++; });

  async function respondentsAfter(
    click: () => Promise<void>, order: number, group: "option" | "answered" | "unanswered",
    { optionId = null, classId = null, currentPage = 1 }: { optionId?: string | null; classId?: string | null; currentPage?: number } = {},
  ) {
    const pending = page.waitForResponse(response => {
      const url = new URL(response.url());
      return response.request().method() === "GET" && url.pathname === respondentsPath(order)
        && url.searchParams.get("group") === group && url.searchParams.get("optionId") === optionId;
    });
    await click();
    const response = await pending;
    expect(response.status()).toBe(200);
    const body = await response.json() as {
      scope: { taskId: string; classId: string | null; paperItemId: string; group: string; optionId: string | null };
      page: number; pageSize: number; total: number;
      items: { taskStudentId: string; name: string; number: string; classId: string; className: string }[];
    };
    expect(body.scope).toEqual({ taskId: fixture.taskId, classId, paperItemId: fixture.paperItemIds[order - 1], group, optionId });
    expect(body).toMatchObject({ page: currentPage, pageSize: 20 });
    await expect(list).toBeVisible();
    return body;
  }

  await page.goto(analysisPath());
  await chart.getByRole("button", { name: /^第1题/ }).click();
  const questionPane = firstDialog.locator(".question-dialog-question-scroll");
  const distributionPane = firstDialog.locator(".question-dialog-distribution-scroll");
  const originalHeading = questionPane.getByRole("heading", { name: "原题", exact: true });
  const optionA = firstDialog.getByRole("button", { name: /选项 A 学生名单/ });
  await expect(questionPane).toHaveAttribute("role", "region");
  await expect(originalHeading).toBeInViewport();
  const originalTopInDialog = () => originalHeading.evaluate(element =>
    element.getBoundingClientRect().top - element.closest("[role=dialog]")!.getBoundingClientRect().top,
  );
  const originalTop = await originalTopInDialog();
  await expect(optionA).toHaveAttribute("aria-expanded", "false");
  await expect(list).toBeHidden();
  expect(listRequests).toBe(0);

  const firstPage = await respondentsAfter(() => optionA.click(), 1, "option", { optionId: "A" });
  await expect(optionA).toHaveAttribute("aria-expanded", "true");
  expect(firstPage.total).toBe(22);
  expect(firstPage.items).toHaveLength(20);
  await expect(list.getByText(firstPage.items[0]!.name, { exact: true })).toBeVisible();
  await expect(distributionPane).toHaveAttribute("role", "region");
  await expect(originalHeading).toBeInViewport();
  expect(await originalTopInDialog()).toBeCloseTo(originalTop, 0);
  const questionBounds = (await questionPane.boundingBox())!;
  const distributionBounds = (await distributionPane.boundingBox())!;
  expect(questionBounds.x + questionBounds.width).toBeLessThan(distributionBounds.x);
  const optionTop = (await optionA.boundingBox())!.y;

  // Simulate a long original question alongside the real 20-row roster.
  const stem = questionPane.locator(".blocks-view").first();
  await stem.evaluate(element => { element.style.minHeight = "1000px"; });
  await questionPane.evaluate(element => { element.scrollTop = 0; });
  await distributionPane.evaluate(element => { element.scrollTop = 0; });
  await distributionPane.hover();
  await page.mouse.wheel(0, 220);
  await expect.poll(() => distributionPane.evaluate(element => element.scrollTop)).toBeGreaterThan(0);
  expect(await questionPane.evaluate(element => element.scrollTop)).toBe(0);
  expect(await originalTopInDialog()).toBeCloseTo(originalTop, 0);
  expect((await optionA.boundingBox())!.y).toBeCloseTo(optionTop, 0);

  const rosterOffset = await distributionPane.evaluate(element => element.scrollTop);
  await questionPane.hover();
  await page.mouse.wheel(0, 220);
  await expect.poll(() => questionPane.evaluate(element => element.scrollTop)).toBeGreaterThan(0);
  expect(await distributionPane.evaluate(element => element.scrollTop)).toBe(rosterOffset);
  await stem.evaluate(element => { element.style.removeProperty("min-height"); });
  await questionPane.evaluate(element => { element.scrollTop = 0; });

  const next = list.getByRole("button", { name: "下一页", exact: true });
  const secondPage = await respondentsAfter(() => next.click(), 1, "option", { optionId: "A", currentPage: 2 });
  expect(secondPage.total).toBe(22);
  expect(secondPage.items).toHaveLength(2);
  await expect(list.getByText(secondPage.items[0]!.name, { exact: true })).toBeVisible();
  await expect(list.getByText(firstPage.items[0]!.name, { exact: true })).toHaveCount(0);
  expect(new Set([...firstPage.items, ...secondPage.items].map(student => student.taskStudentId)))
    .toEqual(new Set(submitted.map(student => student.taskStudentId)));

  const optionB = firstDialog.getByRole("button", { name: /选项 B 学生名单/ });
  const emptyOption = await respondentsAfter(() => optionB.click(), 1, "option", { optionId: "B" });
  expect(emptyOption).toMatchObject({ total: 0, items: [] });
  await expect(optionA).toHaveAttribute("aria-expanded", "false");
  await expect(optionB).toHaveAttribute("aria-expanded", "true");
  await expect(list).toContainText(/暂无|没有|无人/);
  const unanswered = firstDialog.getByRole("button", { name: /未作答学生名单/ });
  expect(await respondentsAfter(() => unanswered.click(), 1, "unanswered")).toMatchObject({ total: 0, items: [] });
  const answered = firstDialog.getByRole("button", { name: /已作答学生名单/ });
  expect(await respondentsAfter(() => answered.click(), 1, "answered")).toMatchObject({ total: 22 });
  await firstDialog.getByRole("button", { name: "下一题", exact: true }).click();
  await expect(secondDialog).toBeVisible();
  await expect(list).toBeHidden();

  const classId = fixture.classIds[0] as string;
  const expectedClass = submitted.filter(student => student.classId === classId);
  const comparedStudent = expectedClass[0]!;
  await page.goto(analysisPath({ classId }));
  const secondQuestion = chart.getByRole("button", { name: /^第2题/ });
  await secondQuestion.click();
  for (const optionId of ["A", "B"]) {
    const button = secondDialog.getByRole("button", { name: new RegExp(`选项 ${optionId} 学生名单`) });
    const result = await respondentsAfter(() => button.click(), 2, "option", { classId, optionId });
    expect(result.total).toBe(expectedClass.length);
    expect(result.items.every(student => student.classId === classId)).toBe(true);
    expect(new Set(result.items.map(student => student.taskStudentId))).toEqual(new Set(expectedClass.map(student => student.taskStudentId)));
    await expect(list.getByText(comparedStudent.name, { exact: true })).toBeVisible();
  }
  await secondDialog.getByRole("button", { name: "关闭此对话框", exact: true }).click();
  await expect(secondDialog).toBeHidden();
  await secondQuestion.click();
  await expect(secondDialog.getByRole("button", { name: /选项 B 学生名单/ })).toHaveAttribute("aria-expanded", "false");
  await expect(list).toBeHidden();
});

test("学生得分率和成绩明细都可打开同一份只读作答", async ({ page }) => {
  await login(page);
  let resultReads = 0, ratingWrites = 0;
  page.on("request", request => {
    const path = new URL(request.url()).pathname;
    if (request.method() === "GET" && path === api("results")) resultReads++;
    if (["PUT", "DELETE"].includes(request.method()) && /\/(?:grade|grading-draft)$/.test(path)) ratingWrites++;
  });
  await page.goto(analysisPath({ pageSize: "100" }));
  const chart = page.getByTestId("student-score-chart");
  const matrix = page.getByTestId("live-analysis-matrix");
  const losses = page.getByTestId("student-score-losses");
  await expect(chart).toBeVisible();
  await expect(matrix.getByRole("heading", { name: "成绩明细", exact: true })).toBeVisible();
  const [chartBounds, matrixBounds] = await Promise.all([chart.boundingBox(), matrix.boundingBox()]);
  expect(matrixBounds!.y).toBeGreaterThanOrEqual(chartBounds!.y + chartBounds!.height);
  expect(new URL(page.url()).searchParams.has("matrixDisplay")).toBe(false);
  await expect(losses).toBeHidden();
  const axis = chart.locator(".scores-axis-row");
  await expect(axis.getByText("0%", { exact: true })).toBeVisible();
  await expect(axis.getByText("100%", { exact: true })).toBeVisible();
  const rows = chart.locator(".scores-row");
  const pending = chart.getByTestId("student-score-not-graded");
  await expect(pending.filter({ hasText: "待阅" }).first()).toBeAttached();
  await expect(pending.filter({ hasText: /未提交|未交/ }).first()).toBeAttached();
  await expect(rows.filter({ has: page.getByTestId("student-score-not-graded") }).getByTestId("student-score-bar")).toHaveCount(0);

  const gradedName = fixture.students[2].name as string;
  const gradedMatrixRow = matrix.getByTestId("matrix-student-row").filter({ has: page.getByText(gradedName, { exact: true }) });
  const matrixTotal = gradedMatrixRow.getByTestId("matrix-total-score");
  await expect(matrixTotal).toHaveText(/^80\s*分$/);
  await expect(matrixTotal).toHaveAttribute("title", /百分制总分\s*80\s*分.*原始\s*20\s*\/\s*25\s*分/);
  const gradedRow = rows.filter({ has: page.getByTestId("student-score-name").and(page.getByText(gradedName, { exact: true })) });
  const name = gradedRow.getByTestId("student-score-name");
  const bar = gradedRow.getByTestId("student-score-bar");
  await expect(name).toBeVisible();
  await expect(bar).toContainText("80%");
  await expect(bar).toHaveAccessibleName(new RegExp(`${gradedName}.*学号\\s+.+得分率\\s*80%.*总分\\s*20\\s*分`));
  await expect(bar).toHaveAttribute("aria-pressed", "false");
  const [nameBounds, trackBounds, barBounds] = (await Promise.all([
    name.boundingBox(), gradedRow.locator(".scores-track").boundingBox(), bar.locator("i").boundingBox(),
  ])).map(bounds => bounds!);
  const barCenterY = barBounds.y + barBounds.height / 2;
  expect(nameBounds.x + nameBounds.width).toBeLessThan(barBounds.x);
  expect(barCenterY).toBeGreaterThanOrEqual(nameBounds.y);
  expect(barCenterY).toBeLessThanOrEqual(nameBounds.y + nameBounds.height);
  expect(Math.abs(barBounds.x - trackBounds.x)).toBeLessThanOrEqual(2);
  expect(Math.abs(barBounds.x + barBounds.width - (trackBounds.x + trackBounds.width * 20 / 25))).toBeLessThanOrEqual(2);

  const drawer = page.getByTestId("live-analysis-inspector");
  const matrixAnswer = matrix.getByRole("button", { name: `${gradedName} 第1题 0分`, exact: true });
  const matrixScroll = matrix.getByTestId("matrix-scroll");
  await matrixAnswer.scrollIntoViewIfNeeded();
  const matrixUrl = new URL(page.url());
  const matrixPosition = await matrixScroll.evaluate(element => element.scrollTop);
  const pagePosition = await page.evaluate(() => window.scrollY);
  const readsBeforeDetail = resultReads;
  const readAnswer = page.waitForResponse(response => {
    const url = new URL(response.url());
    return response.request().method() === "GET" && url.pathname === api(`answers/${fixture.zeroAnswerId}`)
      && url.searchParams.get("includeExplanation") === "true";
  });
  await matrixAnswer.click();
  expect((await readAnswer).status()).toBe(200);
  await expect(drawer.getByRole("heading", { name: `${gradedName} · 第1题`, exact: true })).toBeVisible();
  const content = (heading: string) => drawer.locator("section").filter({
    has: page.getByRole("heading", { name: heading, exact: true }),
  });
  const question = content("题目");
  await expect(question.getByText("阅卷验证第1题 · single", { exact: true })).toBeInViewport();
  await expect(question.getByText("选项甲", { exact: true })).toBeVisible();
  await expect(question.getByText("选项乙", { exact: true })).toBeVisible();
  const images = question.getByAltText("阅卷实验配图", { exact: true });
  await expect(images).toHaveCount(2);
  await expect.poll(() => images.evaluateAll(nodes => nodes.every(node => (node as HTMLImageElement).naturalWidth > 0))).toBe(true);
  await expect(content("学生作答")).toContainText(/A\.\s*选项甲/);
  await expect(content("参考答案")).toContainText(/A\.\s*选项甲/);
  await expect(drawer).toContainText(/正式得分[：:]?\s*0\s*\/\s*5\s*分/);
  await page.keyboard.press("Escape");
  await expect(drawer).toBeHidden();
  await expect(losses).toBeHidden();
  await expect.poll(() => new URL(page.url()).searchParams.has("answerId")).toBe(false);
  const closedUrl = new URL(page.url());
  expect(closedUrl.pathname).toBe(matrixUrl.pathname);
  for (const key of ["pageSize", "classId", "detailSort"]) {
    expect(closedUrl.searchParams.get(key)).toBe(matrixUrl.searchParams.get(key));
  }
  await expect.poll(async () => Math.abs(await matrixScroll.evaluate(element => element.scrollTop) - matrixPosition)).toBeLessThanOrEqual(2);
  await expect.poll(async () => Math.abs(await page.evaluate(() => window.scrollY) - pagePosition)).toBeLessThanOrEqual(2);
  await expect(matrixAnswer).toBeInViewport();
  expect(resultReads).toBe(readsBeforeDetail);

  await bar.click();
  await expect(bar).toHaveAttribute("aria-pressed", "true");
  const firstLoss = losses.getByRole("button", { name: /第1题/ });
  await expect(firstLoss).toContainText(/0\s*\/\s*5/);
  await expect(firstLoss).toContainText(/失\s*5\s*分/);
  await page.screenshot({ path: "artifacts/task-analysis/student-score-chart-1440.png", fullPage: true, animations: "disabled" });
  await firstLoss.click();
  await expect(drawer.getByRole("heading", { name: `${gradedName} · 第1题`, exact: true })).toBeVisible();
  await expect(drawer).toContainText("学生作答");
  await expect(drawer).toContainText("参考答案");
  expect(new URL(page.url()).searchParams.get("answerId")).toBe(fixture.zeroAnswerId);
  await expect(drawer.getByRole("button", { name: "确认评分", exact: true })).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(drawer).toBeHidden();

  await expect(chart).toBeVisible();
  await expect(matrix).toBeVisible();
  expect(ratingWrites).toBe(0);
});

test("颜色矩阵区分正式得分、待阅和未交；只读答案核查不写入评分草稿", async ({ page }) => {
  await login(page);
  const draftBefore = await read(page, `answers/${fixture.draftAnswerId}`);
  expect(draftBefore.gradingDraft).not.toBeNull();
  let writes = 0;
  page.on("request", request => { if (["PUT", "DELETE"].includes(request.method()) && /\/(?:grade|grading-draft)(?:\?|$)/.test(request.url())) writes++; });
  await page.goto(matrixPath({ pageSize: "100" }));
  const matrix = page.getByTestId("live-analysis-matrix");
  await expect(matrix).toBeVisible();
  await expect(page.getByTestId("student-score-chart")).toBeVisible();
  await expect(page.getByTestId("live-analysis-stats")).toBeVisible();
  await expect(matrix.locator('[aria-label="成绩标记"]')).toBeVisible();
  const full = matrix.locator(".result-cell.score-full").first();
  const pending = matrix.locator(".result-cell.score-pending").first();
  const rows = matrix.getByTestId("matrix-student-row");
  const empty = rows.locator(".score-empty").first();
  const zero = matrix.getByRole("button", { name: `${fixture.students[2].name} 第1题 0分`, exact: true });
  await expect(full).toBeVisible();
  expect((await rows.first().boundingBox())!.height).toBeLessThanOrEqual(55);
  await expect(pending).toHaveAccessibleName(/待阅/);
  await expect(empty).toHaveAttribute("title", /未交|未提交/);
  await expect(empty).toHaveText(/^\d+$/);
  await expect(zero).toHaveClass(/\bscore-zero\b/);
  await expect(zero).toHaveText("1");
  await expect(zero).toHaveAttribute("title", /百分制\s*0\s*分.*原始\s*0\s*\/\s*5\s*分/);
  await expect(zero).toHaveAttribute("data-score-rate", "0");
  await expect(full).toHaveAccessibleName(/100\s*分$/);
  await expect(full).toHaveAttribute("title", /百分制\s*100\s*分.*原始\s*5\s*\/\s*5\s*分/);
  await expect(full).toHaveAttribute("data-score-rate", "100");
  expect(await pending.getAttribute("data-score-rate")).toBeNull();
  expect(await empty.getAttribute("data-score-rate")).toBeNull();
  const colors = await Promise.all([full, zero, pending, empty].map(cell => cell.evaluate(element => getComputedStyle(element).backgroundColor)));
  expect(new Set(colors).size).toBe(4);
  await page.screenshot({ path: "artifacts/task-analysis/matrix-1440.png", fullPage: true, animations: "disabled" });
  await page.goto(matrixPath({ pageSize: "100", answerId: fixture.draftAnswerId }));
  await expect(matrix).toContainText("未开始");
  await expect(matrix).toContainText("答题中");
  await expect(matrix).toContainText("待阅");
  const results = await read(page, "results?pageSize=100");
  for (const row of results.items.filter((row: any) => row.answerStatus !== "submitted")) {
    expect(row.totalScore).toBeNull();
    expect(row.cells.every((cell: any) => cell.answerId === null && cell.score === null && cell.gradingState === "not_applicable")).toBe(true);
  }
  const drawer = page.getByTestId("live-analysis-inspector");
  await expect(drawer).toBeVisible();
  await expect(drawer).toContainText("学生作答");
  await expect(drawer).toContainText("参考答案");
  await expect(drawer).toContainText("正式得分");
  await expect(drawer).toContainText("正式评语");
  await expect(drawer).toContainText("本题另有评分草稿");
  await expect(drawer.getByRole("group", { name: "本题得分", exact: true })).toHaveCount(0);
  await expect(drawer.getByRole("button", { name: "确认评分", exact: true })).toHaveCount(0);
  await page.screenshot({ path: "artifacts/task-analysis/inspector-1440.png", fullPage: true, animations: "disabled" });
  expect(writes).toBe(0);
  const draftAfter = await read(page, `answers/${fixture.draftAnswerId}`);
  expect(draftAfter.version).toBe(draftBefore.version);
  expect(draftAfter.gradingDraft).toEqual(draftBefore.gradingDraft);
});

test("矩阵进入阅卷明确改分，再回原分析位置刷新统计和矩阵", async ({ page }) => {
  await login(page);
  const row = fixture.students[0];
  await grade(page, row.answerIds[3], 4);
  const original = { view: "matrix", matrixDisplay: "table", page: "1", pageSize: "100", questionPage: "1", classId: row.classId, answerId: row.answerIds[4] };
  await page.goto(analysisPath(original));
  const drawer = page.getByTestId("live-analysis-inspector");
  await expect(drawer).toBeVisible();
  await drawer.getByRole("link", { name: "进入阅卷", exact: true }).click();
  await expect(page).toHaveURL(/\/grading\?/);
  const picker = page.getByRole("group", { name: "本题得分", exact: true });
  await expect(picker.getByRole("radio").first()).toBeEnabled();
  await picker.getByRole("radio", { name: "满分5分", exact: true }).check();
  await page.getByLabel("教师评语", { exact: true }).fill("参考与作答核查完成");
  await page.getByRole("button", { name: "确认评分", exact: true }).click();
  await expect(page.getByTestId("live-grading-answer")).toContainText("5分 · 已阅");
  await page.getByRole("button", { name: "返回原分析位置", exact: true }).click();
  await expect(page).toHaveURL(/\/analysis\?/);
  const returned = new URL(page.url());
  for (const [key, value] of Object.entries(original)) expect(returned.searchParams.get(key)).toBe(value);
  await expect(page.getByTestId("live-analysis-inspector")).toContainText("5分");
  const answer = await read(page, `answers/${row.answerIds[4]}`);
  expect(answer.score).toBe(5);
  expect(answer.gradingDraft).toBeNull();
  const results = await read(page, `results?pageSize=100&classId=${row.classId}`);
  expect(results.items.find((item: any) => item.taskStudentId === row.taskStudentId).totalScore).toBe(24);
  const updatedMatrixRow = page.getByTestId("matrix-student-row").filter({ has: page.getByText(row.name, { exact: true }) });
  await expect(updatedMatrixRow.getByTestId("matrix-total-score")).toHaveText(/^96\s*分$/);
  await page.reload();
  await expect(page.getByTestId("live-analysis-inspector")).toContainText("5分");
  expect(new URL(page.url()).searchParams.get("classId")).toBe(row.classId);
});

test("分析三桌面尺寸和两种侧栏下只局部横向滚动，图文核查可用", async ({ page }) => {
  await login(page);
  for (const [width, height] of [[1280, 720], [1440, 900], [1920, 1080]]) {
    await page.setViewportSize({ width: width!, height: height! });
    await page.goto(matrixPath({ pageSize: "100" }));
    await expect(page.getByTestId("live-analysis-matrix")).toBeVisible();
    const heading = page.getByTestId("live-analysis-heading");
    for (const compact of [false, true]) {
      await collapsed(page, compact);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      await expect(heading.getByRole("combobox", { name: "分析班级", exact: true })).toBeInViewport();
      await expect(heading.getByRole("button", { name: "任务详情", exact: true })).toBeInViewport();
      await expect(heading.getByRole("button", { name: "更多", exact: true })).toBeInViewport();
      expect((await heading.boundingBox())!.height).toBeLessThanOrEqual(120);
      await page.screenshot({ path: `test-results/analysis-${width}-${compact ? "compact" : "expanded"}.png`, fullPage: true, animations: "disabled" });
    }
  }
  await page.goto(matrixPath({ pageSize: "100", answerId: fixture.zeroAnswerId }));
  const drawer = page.getByTestId("live-analysis-inspector");
  await expect(drawer).toBeVisible();
  await expect(drawer.locator("img").first()).toBeVisible();
  await expect.poll(() => drawer.locator("img").evaluateAll(images => images.every(image => (image as HTMLImageElement).complete && (image as HTMLImageElement).naturalWidth > 0))).toBe(true);
});

test("分析教师隔离、学生拒绝；错误任务深链不展示旧答案", async ({ page, browser }) => {
  await login(page);
  await page.goto(matrixPath({ pageSize: "100", answerId: fixture.zeroAnswerId }, fixture.otherTaskId));
  await expect(page.getByTestId("live-analysis-matrix")).toBeVisible();
  await expect(page.getByTestId("live-analysis-inspector")).toContainText("该答案不在当前页和班级范围");
  await expect(page.getByTestId("live-analysis-inspector").getByRole("link", { name: "进入阅卷", exact: true })).toHaveCount(0);
  for (const credentials of [otherTeacher, student]) {
    const context = await browser.newContext({ baseURL });
    const other = await context.newPage();
    await login(other, credentials);
    for (const suffix of ["analysis", "results"]) {
      const response = await other.request.get(api(suffix));
      expect(response.status()).toBe(credentials === student ? 403 : 404);
    }
    await other.goto(analysisPath());
    if (credentials === student) {
      await expect(other).toHaveURL(/\/live\/student\/tasks$/);
      await expect(other.getByTestId("live-sidebar")).toHaveCount(0);
    } else await expect(other.getByTestId("live-analysis-stats")).toHaveCount(0);
    await context.close();
  }
});

test("得分图滚动续载和独立排序，局部失败与切班隔离旧结果", async ({ page }) => {
  await login(page);
  let summaryReads = 0, detailReads = 0;
  const scoreQueries: URLSearchParams[] = [];
  page.on("request", request => {
    if (request.method() !== "GET") return;
    const url = new URL(request.url());
    if (url.pathname === api("analysis")) summaryReads++;
    if (url.pathname !== api("results")) return;
    if (url.searchParams.get("pageSize") === "50") detailReads++;
    else scoreQueries.push(url.searchParams);
  });
  await page.goto(analysisPath());
  const scores = page.getByTestId("student-score-chart");
  const scoreScroll = scores.getByTestId("student-scores-scroll");
  const scoreNames = scores.getByTestId("student-score-name");
  const matrix = page.getByTestId("live-analysis-matrix");
  const detailRows = matrix.getByTestId("matrix-student-row");
  const performance = page.getByTestId("question-performance-chart");
  const distribution = page.getByTestId("student-score-distribution");
  const bands = distribution.getByTestId("student-score-distribution-band");
  const bandCounts = () => bands.evaluateAll(elements => elements.map(element => element.getAttribute("data-count")));
  await expect(distribution).toBeVisible();
  await expect(matrix).toBeVisible();
  await expect(detailRows).toHaveCount(24);
  await expect(page.locator('[aria-label="学生分页"], [aria-label="题目分组"]')).toHaveCount(0);
  const originalDetailRows = await detailRows.allTextContents();
  expect(summaryReads).toBe(1);
  expect(detailReads).toBe(1);
  const originalBands = await bandCounts();
  await expect(scoreNames.nth(19)).toBeAttached();
  await scoreScroll.evaluate(element => { element.scrollTop = element.scrollHeight - element.clientHeight; });
  await expect(scoreNames).toHaveCount(24);
  expect(scoreQueries.some(query => query.get("page") === "2" && query.get("pageSize") === "20")).toBe(true);
  await scoreScroll.evaluate(element => { element.scrollTop = 0; });
  const visibleRows = await scoreScroll.evaluate(element => {
    const viewport = element.getBoundingClientRect();
    return [...element.querySelectorAll('[data-testid="student-score-name"]')].filter(row => {
      const bounds = row.getBoundingClientRect();
      return bounds.top >= viewport.top && bounds.bottom <= viewport.bottom;
    }).length;
  });
  expect(visibleRows).toBe(20);
  const dragBy = scoreNames.nth(8);
  await dragBy.scrollIntoViewIfNeeded();
  const dragBounds = (await dragBy.boundingBox())!;
  const dragX = dragBounds.x + dragBounds.width / 2;
  const dragY = dragBounds.y + dragBounds.height / 2;
  await page.mouse.move(dragX, dragY);
  await page.mouse.down();
  await page.mouse.move(dragX, dragY - 88, { steps: 8 });
  await page.mouse.up();
  await expect.poll(() => scoreScroll.evaluate(element => element.scrollTop)).toBeGreaterThan(44);
  await expect(page.getByTestId("live-analysis-inspector")).toBeHidden();
  await expect(matrix).toBeVisible();
  expect(await detailRows.allTextContents()).toEqual(originalDetailRows);
  expect(await bandCounts()).toEqual(originalBands);
  expect(summaryReads).toBe(1);
  expect(detailReads).toBe(1);

  const expectResultsSort = (pageSize: string, sort: string) => page.waitForResponse(response => {
    const url = new URL(response.url());
    return response.ok() && url.pathname === api("results") && url.searchParams.get("page") === "1"
      && url.searchParams.get("pageSize") === pageSize && url.searchParams.get("sort") === sort;
  });
  const roster: TaskResultsPage = await read(page, "results?pageSize=100");
  const complete = roster.items.filter(row => row.totalScore !== null);
  const lowest = [...complete].sort((a, b) => a.totalScore! - b.totalScore!)[0]!;
  const highest = [...complete].sort((a, b) => b.totalScore! - a.totalScore!)[0]!;
  for (const panel of [scoreScroll, matrix, performance]) {
    await panel.evaluate(element => element.setAttribute("data-sort-regression", "mounted"));
  }
  async function sortWithPendingRead(label: string, pageSize: string, order: string) {
    const matches = (url: URL) => url.pathname === api("results")
      && url.searchParams.get("page") === "1" && url.searchParams.get("pageSize") === pageSize
      && url.searchParams.get("sort") === order;
    let release!: () => void;
    const gate = new Promise<void>(resolve => { release = resolve; });
    await page.route(matches, async route => {
      await gate;
      await route.continue();
    }, { times: 1 });
    const priorScores = await scoreNames.allTextContents();
    const priorDetails = await detailRows.allTextContents();
    const request = page.waitForRequest(request => matches(new URL(request.url())));
    const response = expectResultsSort(pageSize, order);
    try {
      await page.getByRole("combobox", { name: label, exact: true }).selectOption(order);
      await request;
      await page.evaluate(() => new Promise<void>(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))));
      for (const panel of [scoreScroll, matrix, performance]) {
        await expect(panel).toHaveAttribute("data-sort-regression", "mounted");
      }
      await expect(scoreNames).toHaveText(priorScores);
      await expect(detailRows).toHaveText(priorDetails);
    } finally {
      release();
    }
    await response;
    for (const panel of [scoreScroll, matrix, performance]) {
      await expect(panel).toHaveAttribute("data-sort-regression", "mounted");
    }
  }
  await sortWithPendingRead("学生得分排序", "20", "score_asc");
  await expect(scoreNames.first()).toHaveText(lowest.student.name);
  expect(await detailRows.allTextContents()).toEqual(originalDetailRows);
  expect(detailReads).toBe(1);

  const firstScoreReads = () => scoreQueries.filter(query => query.get("page") === "1").length;
  const scoreReads = firstScoreReads();
  await sortWithPendingRead("成绩明细排序", "50", "score_desc");
  await expect(detailRows.first()).toContainText(highest.student.name);
  expect(firstScoreReads()).toBe(scoreReads);

  const secondDetailReads = detailReads;
  const summary = await read(page, "analysis");
  const ratesAscending = [...summary.questions].sort((a, b) =>
    (a.rate ?? Infinity) - (b.rate ?? Infinity) || a.order - b.order);
  await page.getByRole("combobox", { name: "逐题表现排序", exact: true }).selectOption("rate_asc");
  await expect(performance.locator(".question-number")).toHaveText(ratesAscending.map(question => `第${question.order}题`));
  expect(firstScoreReads()).toBe(scoreReads);
  expect(detailReads).toBe(secondDetailReads);
  expect(summaryReads).toBe(1);
  expect(await bandCounts()).toEqual(originalBands);
  expect(Object.fromEntries(new URL(page.url()).searchParams)).toMatchObject({
    scoreSort: "score_asc", questionSort: "rate_asc", detailSort: "score_desc",
  });

  await page.goto(matrixPath({ pageSize: "100" }));
  await expect(matrix).toBeVisible();
  const firstClass = fixture.classIds[0], secondClass = fixture.classIds[1];
  const first = await read(page, `results?pageSize=100&classId=${firstClass}`);
  const second = await read(page, `results?pageSize=100&classId=${secondClass}`);
  const firstSummary = await read(page, `analysis?classId=${firstClass}`);
  const secondSummary = await read(page, `analysis?classId=${secondClass}`);
  let release!: () => void, captured!: () => void, failedResults = false, failedSummary = false;
  const gate = new Promise<void>(resolve => { release = resolve; });
  const seen = new Promise<void>(resolve => { captured = resolve; });
  await page.route(`**/api/v1/teacher/tasks/${fixture.taskId}/results?*`, async route => {
    const url = route.request().url();
    const classId = new URL(url).searchParams.get("classId");
    if (classId === firstClass) {
      captured();
      await gate;
      await route.fulfill({ status: 200, json: requestedResults(first, url) }).catch(() => undefined);
    }
    else if (classId === secondClass && failedResults) await route.fulfill({ status: 503, json: { error: { code: "DEPENDENCY_UNAVAILABLE", message: "隔离测试读取失败" } } });
    else await route.continue();
  });
  await page.route(`**/api/v1/teacher/tasks/${fixture.taskId}/analysis?*`, async route => {
    const classId = new URL(route.request().url()).searchParams.get("classId");
    if (classId === firstClass && failedSummary) await route.fulfill({ status: 503, json: { error: { code: "DEPENDENCY_UNAVAILABLE", message: "隔离测试概览读取失败" } } });
    else await route.continue();
  });
  const heading = page.getByTestId("live-analysis-heading");
  const choose = async (className: string) => {
    await heading.getByRole("combobox", { name: "分析班级", exact: true }).press("Enter");
    await page.getByRole("option", { name: className, exact: true }).click();
  };
  await choose(first.items[0].student.className);
  await seen;
  await expect(matrix).toHaveCount(0);
  await expect(performance).toBeVisible();
  await expect.poll(bandCounts).toEqual(firstSummary.distribution.map((band: any) => String(band.count)));
  await choose(second.items[0].student.className);
  await expect(matrix).toContainText(second.items[0].student.name);
  await expect.poll(bandCounts).toEqual(secondSummary.distribution.map((band: any) => String(band.count)));
  release();
  await expect.poll(() => new URL(page.url()).searchParams.get("classId")).toBe(secondClass);
  await expect(matrix.getByText(first.items[0].student.name, { exact: true })).toHaveCount(0);
  failedResults = true;
  await heading.getByRole("button", { name: "更多", exact: true }).click();
  await page.getByRole("menuitem", { name: "刷新分析", exact: true }).click();
  await expect(page.getByTestId("live-analysis-page")).toContainText("当前保留上次结果");
  await expect(scores.getByText(second.items[0].student.name, { exact: true })).toBeAttached();
  await expect(matrix).toContainText(second.items[0].student.name);
  await expect(performance).toBeVisible();

  failedSummary = true;
  await choose(first.items[0].student.className);
  await expect(page.getByTestId("live-analysis-page")).toContainText("服务暂时不可用");
  await expect(matrix).toContainText(first.items[0].student.name);
  await expect(matrix.getByText(second.items[0].student.name, { exact: true })).toHaveCount(0);
  await expect(performance).toHaveCount(0);
  await expect(distribution).toHaveCount(0);
  await expect(page.getByTestId("live-analysis-stats")).toHaveCount(0);
});

test("同人核验保留分析位置；共享会话换成学生清除统计、答案及图片", async ({ page, context }) => {
  await login(page);
  await page.goto(matrixPath({ pageSize: "100", answerId: fixture.zeroAnswerId }));
  await expect(page.getByTestId("live-analysis-inspector")).toContainText("参考答案");
  const me = page.waitForResponse(response => new URL(response.url()).pathname === "/api/v1/me" && response.status() === 200);
  await requestSessionCheck(page);
  await me;
  await expect(page.getByTestId("live-analysis-inspector")).toContainText("参考答案");
  expect(new URL(page.url()).searchParams.get("answerId")).toBe(fixture.zeroAnswerId);
  const other = await context.newPage();
  await other.goto("/live/account");
  await other.getByRole("button", { name: "退出登录", exact: true }).click();
  await expect(other).toHaveURL(/\/live\/login/);
  await expect(page).toHaveURL(/\/live\/login/);
  await login(other, student);
  await expect(page).toHaveURL(/\/live\/student\/tasks$/);
  await expect(page.getByTestId("live-analysis-page")).toHaveCount(0);
  await expect(page.getByTestId("live-analysis-inspector")).toHaveCount(0);
  await expect(page.getByTestId("live-sidebar")).toHaveCount(0);
});

test("学生逐行独立横拖，超长试卷和后续学生仍能定位作答", async ({ page }) => {
  await login(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await collapsed(page, false);
  const original = await read(page, "results?pageSize=100");
  const originalAnalysis = await read(page, "analysis");
  const taskResponse = await page.request.get(`/api/v1/teacher/tasks/${fixture.taskId}`);
  const originalTask = await taskResponse.json();
  const answerTemplate = await read(page, `answers/${fixture.students[2].answerIds[3]}`);
  const uuid = (number: number) => `f0000000-0000-4000-8000-${number.toString(16).padStart(12, "0")}`;
  const model = original.items.find((row: any) => row.answerStatus === "submitted");
  const studentCount = 100;
  function simulatePaper(questionCount: number, partialQuestion: number) {
    const questions = Array.from({ length: questionCount }, (_, index) => ({
      ...original.questions[index % original.questions.length], paperItemId: uuid(index + 1), order: index + 1,
    }));
    const items = Array.from({ length: studentCount }, (_, index) => ({
      ...model,
      taskStudentId: uuid(2000 + index),
      student: { ...model.student, studentId: uuid(3000 + index), name: `容量学生${index + 1}`, number: String(index + 1).padStart(4, "0") },
      gradingStatus: "graded",
      totalScore: index === 0 ? 2.5 : 0,
      cells: questions.map((question, column) => ({
        paperItemId: question.paperItemId,
        answerId: uuid(10000 + index * questionCount + column),
        answerState: "answered",
        gradingState: "graded",
        score: index === 0 && column === partialQuestion - 1 ? 2.5 : 0,
      })),
    }));
    const task = {
      ...originalTask,
      classes: [{ ...originalTask.classes.find((group: any) => group.classId === model.student.classId), expected: studentCount }],
      paper: { ...originalTask.paper, fullScore: questionCount * 5, questionCount },
      progress: { expected: studentCount, submitted: studentCount, pending: 0, graded: studentCount, questionCount, pendingAnswers: 0, gradedAnswers: questionCount * studentCount },
      questions: questions.map(question => ({ paperItemId: question.paperItemId, order: question.order, questionType: question.questionType, score: question.fullScore })),
    };
    const analysis = {
      ...originalAnalysis,
      stats: {
        expected: studentCount, submitted: studentCount, pending: 0, graded: studentCount,
        average: 0.03, max: 2.5, min: 0, fullScore: questionCount * 5,
      },
      questions: questions.map((question, index) => {
        const template = originalAnalysis.questions[index % originalAnalysis.questions.length];
        const hasPartialScore = index + 1 === partialQuestion;
        return {
          ...template, ...question, gradedCount: studentCount,
          average: hasPartialScore ? 0.03 : 0, rate: hasPartialScore ? 0.5 : 0,
          correctRate: template.correctRate === null ? null : 0, unanswered: 0,
        };
      }),
      distribution: originalAnalysis.distribution.map((band: any) => ({ ...band, count: band.lowerRate === 0 ? studentCount : 0 })),
    };
    return { task, analysis, results: { ...original, questions, items, page: 1, pageSize: studentCount, total: studentCount } };
  }

  let simulated = simulatePaper(70, 70);
  await page.route(`**/api/v1/teacher/tasks/${fixture.taskId}`, route => route.fulfill({ status: 200, json: simulated.task }));
  await page.route(url => url.pathname === api("analysis"), route => route.fulfill({ status: 200, json: simulated.analysis }));
  await page.route(`**/api/v1/teacher/tasks/${fixture.taskId}/results?*`, route => route.fulfill({
    status: 200,
    json: requestedResults(simulated.results, route.request().url()),
  }));
  await page.goto(matrixPath({ pageSize: "100" }));
  const performance = page.getByTestId("question-performance-chart");
  const questionScroll = performance.getByTestId("question-performance-scroll");
  const chartColumns = performance.locator(".question-column");
  await expect.poll(() => questionScroll.evaluate(element => element.scrollWidth - element.clientWidth)).toBeGreaterThan(0);
  await expect.poll(() => questionScroll.evaluate(element => {
    const viewport = element.getBoundingClientRect();
    return [...element.querySelectorAll(".question-column")].filter(column => {
      const bounds = column.getBoundingClientRect();
      return bounds.left >= viewport.left - 1 && bounds.right <= viewport.right + 1;
    }).length;
  })).toBe(20);
  expect(await chartColumns.count()).toBeLessThan(70);
  const nearbyQuestion = chartColumns.nth(9);
  await nearbyQuestion.scrollIntoViewIfNeeded();
  const barBounds = (await nearbyQuestion.boundingBox())!;
  const barX = barBounds.x + barBounds.width / 2;
  const barY = barBounds.y + barBounds.height / 2;
  await page.mouse.move(barX, barY);
  await page.mouse.down();
  await page.mouse.move(barX - 155, barY, { steps: 8 });
  await page.mouse.up();
  await expect.poll(() => questionScroll.evaluate(element => element.scrollLeft)).toBeGreaterThan(100);
  await expect(page.getByRole("dialog", { name: /^第\d+题/ })).toHaveCount(0);
  await questionScroll.evaluate(element => { element.scrollLeft = element.scrollWidth - element.clientWidth; });
  await expect(chartColumns.last()).toHaveAccessibleName(/^第70题 ·/);
  await page.getByRole("combobox", { name: "逐题表现排序", exact: true }).selectOption("rate_desc");
  await expect(chartColumns.first()).toHaveAccessibleName(/^第70题 ·/);
  await expect.poll(() => questionScroll.evaluate(element => element.scrollLeft)).toBe(0);
  const matrix = page.getByTestId("live-analysis-matrix");
  const rows = matrix.getByTestId("matrix-student-row");
  const row = (name: string) => rows.filter({ has: page.getByText(name, { exact: true }) });
  const question = (student: string, order: number, scoreOutOf100: number) => row(student).getByRole("button", { name: `${student} 第${order}题 ${scoreOutOf100}分`, exact: true });
  const strip = (student: string) => row(student).getByTestId("student-question-scroll");
  const first = "容量学生1", second = "容量学生2", last = "容量学生100";
  const firstStrip = strip(first), secondStrip = strip(second);
  const fixedName = row(first).getByText(first, { exact: true });
  await expect(page.getByTestId("student-score-distribution")).toBeVisible();
  const scroll = matrix.getByTestId("matrix-scroll");
  await expect(matrix.locator('[aria-label="题目分组"], [aria-label="学生分页"]')).toHaveCount(0);
  await expect(question(first, 1, 0)).toHaveText("1");
  await expect(question(second, 1, 0)).toHaveText("1");
  await expect.poll(() => firstStrip.evaluate(element => element.scrollWidth - element.clientWidth)).toBeGreaterThan(0);
  const dragTarget = question(first, 20, 0);
  await dragTarget.scrollIntoViewIfNeeded();
  const nameBefore = (await fixedName.boundingBox())!;
  const bounds = (await dragTarget.boundingBox())!;
  const x = bounds.x + bounds.width / 2, y = bounds.y + bounds.height / 2;
  const drawer = page.getByTestId("live-analysis-inspector");
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x - 160, y, { steps: 10 });
  await page.mouse.up();
  await expect.poll(() => firstStrip.evaluate(element => element.scrollLeft)).toBeGreaterThan(100);
  const afterDrag = await firstStrip.evaluate(element => element.scrollLeft);
  await page.mouse.down();
  await page.mouse.move(x - 80, y, { steps: 6 });
  await page.mouse.up();
  await expect.poll(() => firstStrip.evaluate(element => element.scrollLeft)).toBeLessThan(afterDrag - 40);
  expect(await secondStrip.evaluate(element => element.scrollLeft)).toBe(0);
  expect(Math.abs((await fixedName.boundingBox())!.x - nameBefore.x)).toBeLessThanOrEqual(2);
  await expect(drawer).toBeHidden();
  expect(new URL(page.url()).searchParams.has("answerId")).toBe(false);
  await firstStrip.evaluate(element => { element.scrollLeft = element.scrollWidth; });
  await expect(question(first, 70, 50)).toHaveText("70");
  await expect(question(first, 70, 50)).toHaveAttribute("data-score-rate", "50");
  await matrix.screenshot({ path: "artifacts/task-analysis/matrix-70-questions.png", animations: "disabled" });

  simulated = simulatePaper(999, 981);
  const lastRow = simulated.results.items[studentCount - 1]!;
  const lastCell = lastRow.cells[998]!;
  await page.route(url => url.pathname === api(`answers/${lastCell.answerId}`)
    && url.searchParams.get("includeExplanation") === "true", route => route.fulfill({
    status: 200,
    json: { ...answerTemplate, answerId: lastCell.answerId, taskStudentId: lastRow.taskStudentId, student: lastRow.student, paperItemId: lastCell.paperItemId, order: 999, score: 0, explanation: "" },
  }));
  await page.goto(matrixPath({ pageSize: "20", questionPage: "50" }));
  await expect(rows).toHaveCount(50);
  await expect(question(first, 1, 0)).toBeVisible();
  await expect(question(last, 999, 0)).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);

  await firstStrip.evaluate(element => { element.scrollLeft = element.scrollWidth; });
  await expect(question(first, 999, 0)).toHaveText("999");
  const partial = question(first, 981, 50);
  await expect(partial).toHaveClass(/\bscore-partial\b/);
  await expect(partial).toHaveAttribute("data-score-rate", "50");
  await expect(partial).toHaveAttribute("title", /百分制\s*50\s*分.*原始\s*2\.5\s*\/\s*5\s*分/);
  expect(await secondStrip.evaluate(element => element.scrollLeft)).toBe(0);
  await scroll.scrollIntoViewIfNeeded();
  await scroll.evaluate(element => { element.scrollTop = element.scrollHeight - element.clientHeight; });
  await expect(rows).toHaveCount(studentCount);
  await expect(row(first)).toBeAttached();
  await strip(last).scrollIntoViewIfNeeded();
  await strip(last).evaluate(element => { element.scrollLeft = element.scrollWidth; });
  await question(last, 999, 0).click();
  await expect(drawer).toContainText(last);
  const savedLocation = new URL(page.url());
  expect(savedLocation.searchParams.get("detailPage")).toBe("2");
  expect(savedLocation.searchParams.get("page")).toBe("1");
  await page.reload();
  await expect(drawer).toContainText(last);
  await expect(question(last, 999, 0)).toHaveText("999");
});

test("可见分析页自动读取正式改分，保留三个排序及已滚动的位置", async ({ page }) => {
  await login(page);
  await page.clock.install();
  const sorts = { scoreSort: "score_desc", questionSort: "rate_asc", detailSort: "score_asc" };
  await page.goto(analysisPath(sorts));
  const scores = page.getByTestId("student-score-chart");
  const scoreScroll = scores.getByTestId("student-scores-scroll");
  const matrix = page.getByTestId("live-analysis-matrix");
  const detailScroll = matrix.getByTestId("matrix-scroll");
  const performance = page.getByTestId("question-performance-chart");
  const question = performance.locator('[data-question-order="5"]');
  const student = fixture.students[2];
  const scoreBar = scores.locator(".scores-row")
    .filter({ has: page.getByText(student.name, { exact: true }) }).getByTestId("student-score-bar");
  const matrixTotal = matrix.getByTestId("matrix-student-row")
    .filter({ has: page.getByText(student.name, { exact: true }) }).getByTestId("matrix-total-score");
  await expect(scoreBar).toHaveText("80%");
  await expect(matrixTotal).toHaveText("80分");
  const priorQuestion = await question.getAttribute("aria-label");
  await scoreScroll.evaluate(element => { element.scrollTop = element.scrollHeight; });
  await expect(scores.getByTestId("student-score-name")).toHaveCount(fixture.expected);
  for (const [scroller, position] of [[scoreScroll, 70], [detailScroll, 140]] as const) {
    await scroller.evaluate((element, top) => { element.scrollTop = top; }, position);
  }
  const scrollPositions = () => Promise.all([
    scoreScroll.evaluate(element => element.scrollTop),
    detailScroll.evaluate(element => element.scrollTop),
  ]);
  const offsets = await scrollPositions();
  expect(offsets.every(top => top > 0)).toBe(true);
  for (const panel of [scoreScroll, detailScroll, performance]) {
    await panel.evaluate(element => element.setAttribute("data-refresh-regression", "mounted"));
  }

  await grade(page, student.answerIds[4], 1);
  await page.clock.fastForward(16_000);
  await expect(scoreBar).toHaveText("64%");
  await expect(matrixTotal).toHaveText("64分");
  await expect(question).not.toHaveAttribute("aria-label", priorQuestion!);
  expect(Object.fromEntries(new URL(page.url()).searchParams)).toMatchObject(sorts);
  await expect(page.getByRole("combobox", { name: "学生得分排序" })).toHaveValue(sorts.scoreSort);
  await expect(page.getByRole("combobox", { name: "逐题表现排序" })).toHaveValue(sorts.questionSort);
  await expect(page.getByRole("combobox", { name: "成绩明细排序" })).toHaveValue(sorts.detailSort);
  for (const panel of [scoreScroll, detailScroll, performance]) {
    await expect(panel).toHaveAttribute("data-refresh-regression", "mounted");
  }
  expect(await scrollPositions()).toEqual(offsets);
  await expect(scores.getByTestId("student-score-name")).toHaveCount(fixture.expected);
});
