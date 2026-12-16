import { test, expect, type Locator, type Page } from "@playwright/test";
import { chooseSubject, subjectField } from "./subject-select";
import { mkdirSync } from "node:fs";
import type { LearningStudentClassPage } from "../src/live/learning/students/types";

mkdirSync("artifacts/student-analysis", { recursive: true });
const baseURL = process.env.QINGJUAN_E2E_BASE_URL || "http://127.0.0.1:5188";
const raw = process.env.QINGJUAN_E2E_STUDENT_ANALYSIS_FIXTURE;
const fixture = raw ? JSON.parse(raw) : {};
const teacher = { login: process.env.QINGJUAN_E2E_TEACHER_A_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_A_PASSWORD };
const otherTeacher = { login: process.env.QINGJUAN_E2E_TEACHER_B_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_B_PASSWORD };
const student = { login: process.env.QINGJUAN_E2E_STUDENT_LOGIN, password: process.env.QINGJUAN_E2E_STUDENT_PASSWORD };
test.skip(process.env.QINGJUAN_E2E_DISPOSABLE !== "1" || !raw || ![teacher, otherTeacher, student].every(account => account.login && account.password), "学生分析只使用临时数据库、媒体目录及虚构账号");
test.setTimeout(90_000);
const listPath = "/live/teacher/learning/students";
const endpoint = (id = fixture.studentId) => `/api/v1/teacher/learning/students/${id}`;
const defaults = () => ({ subject: "科学", from: fixture.from, to: fixture.to, page: "1", pageSize: "20", knowledgeView: "unit", knowledgePage: "1" });
const profilePath = (query: Record<string, string> = {}, id = fixture.studentId) => `${listPath}/${id}?${new URLSearchParams({ ...defaults(), ...query })}`;
async function login(page: Page, account = teacher) {
  await page.goto("/live/login");
  await page.getByLabel("账号", { exact: true }).fill(account.login!);
  await page.getByLabel("密码", { exact: true }).fill(account.password!);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page.getByTestId("live-identity")).toBeVisible();
}
async function analysis(page: Page, query: Record<string, string> = {}, id = fixture.studentId) {
  const { knowledgePage: _, knowledgeView: __, ...filters } = { ...defaults(), ...query };
  const response = await page.request.get(`${endpoint(id)}?${new URLSearchParams(filters)}`);
  expect(response.status()).toBe(200);
  expect(response.headers()["cache-control"]).toBe("no-store");
  expect(response.headers()["x-trace-id"]).toBeTruthy();
  return response.json();
}
async function answer(page: Page, task: string, id: string) {
  const response = await page.request.get(`/api/v1/teacher/tasks/${task}/answers/${id}`);
  expect(response.status()).toBe(200);
  return response.json();
}
async function metrics(page: Page, values = fixture.expected) {
  for (const [field, value] of Object.entries(values)) {
    await expect(page.getByTestId(`student-metric-${field === "averageRate" ? "average" : field}`)).toHaveText(field === "averageRate" ? `${value}%` : String(value));
  }
}
async function sidebar(page: Page, compact: boolean) {
  const toggle = page.getByTestId("live-sidebar-toggle");
  if (await toggle.getAttribute("aria-expanded") !== String(!compact)) await toggle.click();
  await expect(toggle).toHaveAttribute("aria-expanded", String(!compact));
  await expect.poll(async () => Math.round((await page.getByTestId("live-sidebar").boundingBox())?.width || 0)).toBe(compact ? 72 : 224);
}
const taskRow = (page: Page, taskId: string) => page.getByTestId("student-learning-tasks").locator(".el-table__row").filter({ has: page.locator(`[data-task-id="${taskId}"]`) });
const knowledgeRow = (panel: Locator, kind: string, nodeId: string) => panel.locator(`[data-kind="${kind}"][data-node-id="${nodeId}"]`);
const knowledgeToggle = (row: Locator) => row.getByRole("button");
async function openKnowledgeMap(page: Page) {
  await page.getByTestId("student-learning-knowledge").getByRole("button", { name: "查看导图", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "知识导图", exact: true });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByTestId("student-knowledge-map")).toBeVisible();
  return dialog;
}
async function closeKnowledgeMap(page: Page, dialog: Locator) {
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(page.getByTestId("student-knowledge-map")).toHaveCount(0);
}

test("学生分析入口整班显示，近期成绩着色，点击进入个人分析", async ({ page }) => {
  await login(page);
  await page.getByRole("navigation", { name: "真实服务导航", exact: true }).getByRole("link", { name: "学情分析", exact: true }).click();
  await page.getByRole("navigation", { name: "学情分析分区", exact: true }).getByRole("link", { name: "学生分析", exact: true }).click();
  const list = page.getByTestId("live-learning-students");
  await expect(list).toBeVisible();
  const tiles = list.getByTestId("student-analysis-tile");
  const tile = (id: string) => tiles.and(list.locator(`[data-student-id="${id}"]`));
  await expect(list.getByTestId("student-class-group")).toHaveCount(2);
  await expect(tiles).toHaveCount(25);
  await expect(tile(fixture.studentId)).toContainText("46.67%");
  await expect(tile(fixture.studentId)).toHaveAttribute("data-tone", "low");
  await expect(tile(fixture.currentOnlyId)).toContainText("暂无近期任务");
  await expect(tile(fixture.currentOnlyId)).toHaveAttribute("data-tone", "empty");
  await expect(tile(fixture.departedStudentId)).toContainText(fixture.departedName);
  await expect(tile(fixture.privateStudentId)).toHaveCount(0);
  await page.screenshot({ path: "artifacts/student-analysis/student-list-1440.png", fullPage: true, animations: "disabled" });
  const response = await page.request.get("/api/v1/teacher/learning/students?pageSize=100");
  expect(response.status()).toBe(200);
  const all = await response.json();
  expect(all.total).toBe(25);
  expect(all.items.some((row: any) => row.studentId === fixture.privateStudentId)).toBe(false);
  const history = all.items.find((row: any) => row.studentId === fixture.departedStudentId);
  expect(history).toMatchObject({ name: fixture.departedName, number: fixture.departedNumber, identitySource: "history", currentClass: null });
  expect(all.items.find((row: any) => row.studentId === fixture.currentOnlyId)).toMatchObject({ identitySource: "current", lastTaskAt: null });
  expect(JSON.stringify(all)).not.toMatch(/迁出后的私有新姓名|PRIVATE-AFTER-MOVE|loginName|password|accountUpdatedAt/);
  const classroom = all.classes.find((item: any) => item.classId === fixture.classId);
  await page.getByRole("combobox", { name: "关联班级", exact: true }).press("Enter");
  await page.getByRole("option").filter({ hasText: `${classroom.name} · ${classroom.schoolYear}` }).click();
  await page.getByRole("button", { name: "查询学生", exact: true }).click();
  expect(new URL(page.url()).searchParams.get("classId")).toBe(fixture.classId);
  expect(new URL(page.url()).searchParams.get("page")).toBe("1");
  await expect(list.getByTestId("student-class-group")).toHaveCount(1);
  await expect(tiles).toHaveCount(24);
  await page.getByLabel("学生姓名学号", { exact: true }).fill(fixture.studentNumber);
  await page.getByRole("button", { name: "查询学生", exact: true }).click();
  await expect(tiles).toHaveCount(1);
  await tile(fixture.studentId).click();
  await expect(page.getByTestId("live-student-analysis")).toBeVisible();
  await expect(page).toHaveURL(url =>
    url.pathname === `${listPath}/${fixture.studentId}` &&
    url.searchParams.get("subject") === "科学" &&
    Date.parse(url.searchParams.get("from") ?? "") === Date.parse(fixture.from) &&
    Date.parse(url.searchParams.get("to") ?? "") === Date.parse(fixture.to),
  );
  await metrics(page);
  await page.getByRole("link", { name: "返回学生选择", exact: false }).click();
  await expect(page.getByLabel("学生姓名学号", { exact: true })).toHaveValue(fixture.studentNumber);
  await page.goto(profilePath({}, fixture.currentOnlyId));
  await expect(page.getByTestId("student-metric-assigned")).toHaveText("0");
  await expect(page.getByTestId("student-metric-average")).toHaveText("—");
});

test("同班学生列表默认展开并显示近期成绩，切人保留筛选与位置", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 });
  await login(page);
  const rosterResponse = page.waitForResponse(response => {
    const url = new URL(response.url());
    return response.request().method() === "GET" && url.pathname === "/api/v1/teacher/learning/students"
      && url.searchParams.get("view") === "classes" && url.searchParams.get("classId") === fixture.classId;
  });
  await page.goto(profilePath({ from: fixture.pairFrom, to: fixture.pairTo, page: "2", pageSize: "1" }));
  await metrics(page, { assigned: 2, submitted: 2, pending: 0, graded: 2, averageRate: 70 });
  const profile = page.getByTestId("live-student-analysis");
  const switcher = page.getByTestId("student-class-switcher");
  const list = switcher.getByTestId("student-switcher-list");
  const options = list.getByTestId("student-switcher-option");
  const option = (id: string) => options.and(list.locator(`[data-student-id="${id}"]`));
  const lookup = switcher.getByLabel("搜索同班学生", { exact: true });
  await expect(profile.getByRole("button", { name: /^(学生列表|收起学生列表)$/ })).toHaveCount(0);
  await expect(taskRow(page, fixture.task90)).toBeVisible();
  const roster = await rosterResponse;
  expect(roster.status()).toBe(200);
  expect(new URL(roster.url()).searchParams.get("subject")).toBe("科学");
  const { groups } = await roster.json() as LearningStudentClassPage;
  expect(groups.map(group => group.class.classId)).toEqual([fixture.classId]);
  const classmates = groups[0]!.students.map(card => card.student);
  await expect(list).toBeVisible();
  await expect(options).toHaveCount(classmates.length);
  await expect(option(fixture.studentId)).toHaveAttribute("aria-current", "true");
  await expect(option(fixture.studentId)).toHaveAttribute("data-tone", "low");
  await expect(option(fixture.studentId)).toContainText("46.67%");
  await expect(option(fixture.studentId)).toContainText(/3\s*份已阅/);
  await expect(option(fixture.currentOnlyId)).toHaveAttribute("data-tone", "empty");
  await expect(option(fixture.currentOnlyId)).toContainText("暂无近期任务");
  await expect(option(fixture.privateStudentId)).toHaveCount(0);
  expect(await options.evaluateAll(rows => rows.map(row => row.getAttribute("data-student-id"))))
    .toEqual(classmates.map(student => student.studentId));
  const classmate = classmates.find(student => student.studentId === fixture.currentOnlyId)!;
  await lookup.fill(classmate.number);
  await expect(options).toHaveCount(1);
  await expect(option(classmate.studentId)).toContainText(classmate.name);

  await lookup.fill("当前学生");
  await expect(options).toHaveCount(classmates.filter(student => student.name.includes("当前学生")).length);
  const targetId = (await options.last().getAttribute("data-student-id"))!;
  const target = classmates.find(student => student.studentId === targetId)!;
  await option(targetId).scrollIntoViewIfNeeded();
  const position = await list.evaluate(element => element.scrollTop);
  expect(position).toBeGreaterThan(0);
  let release!: () => void;
  const held = new Promise<void>(resolve => { release = resolve; });
  await page.route(url => url.pathname === endpoint(targetId), async route => {
    await held;
    await route.continue();
  }, { times: 1 });
  const next = page.waitForRequest(request => request.method() === "GET"
    && new URL(request.url()).pathname === endpoint(targetId));
  try {
    await option(targetId).click();
    const filters = new URL((await next).url()).searchParams;
    expect(filters.get("subject")).toBe("科学");
    expect(Date.parse(filters.get("from") ?? "")).toBe(Date.parse(fixture.pairFrom));
    expect(Date.parse(filters.get("to") ?? "")).toBe(Date.parse(fixture.pairTo));
    expect(filters.get("page")).toBe("1");
    expect(filters.get("pageSize")).toBe("1");
    await expect(profile.getByRole("heading", { name: fixture.studentName, exact: true })).toHaveCount(0);
    await expect(taskRow(page, fixture.task90)).toHaveCount(0);
  } finally {
    release();
  }
  await expect(profile.getByRole("heading", { name: target.name, exact: true })).toBeVisible();
  await expect(page.getByTestId("student-metric-assigned")).toHaveText("0");
  await expect(page).toHaveURL(url => url.pathname === `${listPath}/${targetId}`);
  await expect(lookup).toHaveValue("当前学生");
  await expect(list).toBeVisible();
  await expect(option(targetId)).toHaveAttribute("aria-current", "true");
  await expect.poll(async () => Math.abs(await list.evaluate(element => element.scrollTop) - position)).toBeLessThanOrEqual(2);
});

test("近期已阅趋势、全范围汇总与知识点不受明细分页影响", async ({ page }) => {
  await login(page);
  await page.goto(profilePath());
  await metrics(page);
  const first = await analysis(page);
  expect(first.stats).toEqual(fixture.expected);
  expect(first.knowledgeCoverage).toEqual(fixture.coverage);
  expect(first.items).toHaveLength(20);
  expect(first.items.every((row: any) => row.scoreRate === null)).toBe(true);
  const trend = page.getByTestId("student-learning-trend");
  const recentAverage = page.getByTestId("student-recent-average");
  await expect(trend).toHaveAttribute("data-score-rates", "[90,50,0]");
  await expect(recentAverage).toHaveText("46.67%");
  const pointA = first.knowledge.find((row: any) => row.nodeId === fixture.pointA);
  const pointB = first.knowledge.find((row: any) => row.nodeId === fixture.pointB);
  expect(pointA).toMatchObject({ rate: 81.6, scoreSum: 102, fullScoreSum: 125, answerCount: 3, taskCount: 3 });
  expect(pointB).toMatchObject({ rate: 40, scoreSum: 2, fullScoreSum: 5, answerCount: 1, taskCount: 1 });
  const focus = page.getByTestId("student-review-focus");
  await expect(focus).toBeInViewport();
  await expect(focus.getByRole("button", { name: "薄弱考点", exact: true })).toBeVisible();
  await expect(focus).not.toContainText(pointA.name);
  await expect(focus).toContainText(pointB.name);
  const book = first.knowledge.find((row: any) => row.nodeType === "book");
  expect(book).toMatchObject({ scoreSum: 102, fullScoreSum: 125, answerCount: 3 });
  await expect(page.getByTestId("student-learning-knowledge")).toContainText("历史未归类1题次");
  await page.getByTestId("student-learning-tasks").getByLabel("第 2 页", { exact: true }).click();
  await expect(page).toHaveURL(/page=2/);
  await metrics(page);
  const second = await analysis(page, { page: "2" });
  expect(second.stats).toEqual(first.stats);
  expect(second.knowledge).toEqual(first.knowledge);
  expect(second.items).toHaveLength(4);
  expect(second.items.find((row: any) => row.taskId === fixture.zeroTask)).toMatchObject({ scoreRate: 0, totalScore: 0 });
  expect(second.items.find((row: any) => row.taskId === fixture.partialTask)).toMatchObject({ scoreRate: null, totalScore: null, gradingStatus: "pending" });
  await expect(taskRow(page, fixture.zeroTask)).toContainText("0%");
  await expect(taskRow(page, fixture.partialTask)).toContainText("待阅");
  await expect(trend).toHaveAttribute("data-score-rates", "[90,50,0]");
  await expect(recentAverage).toHaveText("46.67%");
  await page.screenshot({ path: "artifacts/student-analysis/profile-page2-1440.png", fullPage: true, animations: "disabled" });
});

test("近期失分点直达跨卷失分题，按题核对后留在原分析页", async ({ page }) => {
  await login(page);
  await page.goto(profilePath({ page: "2" }));
  await metrics(page);
  const focus = page.getByTestId("student-review-focus");
  await expect(focus.getByRole("button", { name: "薄弱考点", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(taskRow(page, fixture.partialTask)).toBeVisible();
  const data = await analysis(page, { page: "2", includeRecentLossPoints: "true" });
  expect(data.recentLossPoints).toEqual([
    { nodeId: fixture.pointA, lossCount: 2, lostScore: 13 },
    { nodeId: fixture.pointB, lossCount: 1, lostScore: 3 },
  ]);
  const pointA = data.knowledge.find((row: any) => row.nodeId === fixture.pointA);
  const pointB = data.knowledge.find((row: any) => row.nodeId === fixture.pointB);
  await expect(focus).not.toContainText(pointA.name);
  await focus.getByRole("button", { name: "近期失分点", exact: true }).click();
  const losses = focus.getByTestId("student-recent-loss-point");
  await expect(losses).toHaveCount(2);
  await expect(losses.first()).toContainText(pointA.name);
  await expect(losses.first()).toContainText(/13\s*分/);
  await expect(losses.first()).toContainText(/2\s*(?:道|题次)/);
  await expect(losses.last()).toContainText(pointB.name);
  const originalURL = page.url();
  await losses.first().click();
  const dialog = page.getByRole("dialog", { name: "近期失分题", exact: true });
  const drawer = dialog.getByTestId("student-point-answers");
  const questions = drawer.getByTestId("student-point-answer-row");
  const tasks = drawer.getByTestId("student-point-answer-task");
  const detail = drawer.getByTestId("student-point-answer-detail");
  await expect(drawer).toBeVisible();
  await expect(drawer).toContainText(pointA.name);
  await expect(questions).toHaveCount(data.recentLossPoints[0].lossCount);
  await expect(tasks).toHaveCount(2);
  await expect(tasks.first()).toContainText("部分阅完多标签任务");
  await expect(tasks.last()).toContainText("10分非百分任务");
  await expect(detail).toContainText("保留题干原文与换行");
  await expect(detail).toContainText("保留的学生答案");
  await expect(detail).toContainText("原样参考答案");
  await expect(detail).toContainText(/2\s*\/\s*5\s*分/);
  await expect(detail).toContainText("按实验条件与记录评分。");
  await questions.last().click();
  await expect(detail).toContainText(/10\s*\/\s*20\s*分/);
  await expect(drawer.getByRole("button", { name: "确认评分", exact: true })).toHaveCount(0);
  await expect(page.getByTestId("student-answer-inspector")).toBeHidden();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(page).toHaveURL(originalURL);
  await expect(losses.first()).toBeInViewport();
  await expect(taskRow(page, fixture.partialTask)).toBeVisible();
});

test("具体考点的全部作答保留跨卷记录，可在当前日期与全部时间间切换", async ({ page }) => {
  await login(page);
  await page.goto(profilePath({ page: "2" }));
  await metrics(page);
  const data = await analysis(page, { page: "2" });
  const point = data.knowledge.find((row: any) => row.nodeId === fixture.pointA);
  const lesson = data.knowledge.find((row: any) => row.nodeId === point.parentId);
  const panel = page.getByTestId("student-learning-knowledge");
  const unitRow = knowledgeRow(panel, "unit", lesson.parentId);
  const lessonRow = knowledgeRow(panel, "lesson", lesson.nodeId);
  const pointRow = knowledgeRow(panel, "point", point.nodeId);
  await knowledgeToggle(unitRow).click();
  await knowledgeToggle(lessonRow).click();
  await knowledgeToggle(pointRow).click();

  const dialog = page.getByRole("dialog", { name: "考点作答记录", exact: true });
  const drawer = dialog.getByTestId("student-point-answers");
  const questions = drawer.getByTestId("student-point-answer-row");
  const tasks = drawer.getByTestId("student-point-answer-task");
  const task = (title: string) => tasks.filter({ hasText: title });
  const detail = drawer.getByTestId("student-point-answer-detail");
  const allTime = drawer.getByRole("button", { name: "全部时间", exact: true });
  const currentTime = drawer.getByRole("button", { name: "当前时间范围", exact: true });
  const currentAttempt = task("10分非百分任务");
  const outsideAttempt = task("90天范围外任务");

  await expect(questions).toHaveCount(4);
  await expect(tasks).toHaveCount(3);
  await expect(outsideAttempt).toHaveCount(0);
  await expect(drawer).not.toContainText(/旧标签零分任务|未交练习|乙教师独立任务/);
  await task("部分阅完多标签任务").getByTestId("student-point-answer-row").last().click();
  await expect(detail).toContainText("待阅");
  await task("90分历史任务").getByTestId("student-point-answer-row").click();
  await expect(detail).toContainText("先核对作答中的关键观察，再对照评分依据。");

  await allTime.click();
  await expect(questions).toHaveCount(5);
  await expect(tasks).toHaveCount(4);
  await outsideAttempt.getByTestId("student-point-answer-row").click();
  await expect(detail).toContainText(/20\s*\/\s*20\s*分/);
  await currentAttempt.getByTestId("student-point-answer-row").click();
  await expect(detail).toContainText(/10\s*\/\s*20\s*分/);
  await currentTime.click();
  await expect(questions).toHaveCount(4);
  await expect(outsideAttempt).toHaveCount(0);

  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(pointRow).toBeInViewport();
  await expect(knowledgeToggle(unitRow)).toHaveAttribute("aria-expanded", "true");
  const query = new URL(page.url()).searchParams;
  expect(query.get("page")).toBe("2");
  expect(Date.parse(query.get("from") ?? "")).toBe(Date.parse(fixture.from));
  expect(Date.parse(query.get("to") ?? "")).toBe(Date.parse(fixture.to));
});

test("翻页时失分集合发生变化会重新读取首批", async ({ page }) => {
  await login(page);
  await page.goto(profilePath());
  await metrics(page);
  const requests: string[] = [];
  await page.route(/\/knowledge\/[^/]+\/answers\?/, async route => {
    const requested = new URL(route.request().url()).searchParams.get("page")!;
    requests.push(requested);
    if (requests.length === 1) {
      const response = await route.fetch();
      await route.fulfill({ response, json: { ...await response.json(), total: 31 } });
    } else if (requested === "2") {
      await route.fulfill({ json: { items: [], page: 2, pageSize: 30, total: 2, revision: "a".repeat(64) } });
    } else {
      await route.continue();
    }
  });
  await page.getByRole("button", { name: "近期失分点", exact: true }).click();
  await page.getByTestId("student-recent-loss-point").first().click();
  const drawer = page.getByTestId("student-point-answers");
  const more = drawer.getByRole("button", { name: "加载更多", exact: true });
  await more.click();
  await expect(drawer.getByTestId("student-point-answer-detail")).toContainText("保留的学生答案");
  await expect(drawer.getByTestId("student-point-answer-row")).toHaveCount(2);
  await expect(more).toHaveCount(0);
  expect(requests).toEqual(["1", "2", "1"]);
});

test("学科与北京时间日期筛选按发布时间，90与50得分率等权得到70", async ({ page }) => {
  await login(page);
  await page.goto(profilePath());
  const toggle = page.getByRole("button", { name: "筛选", exact: true });
  const subject = subjectField(page, "分析学科");
  await expect(subject).toBeHidden();
  await toggle.click();
  await expect(subject).toBeVisible();
  const beijingDay = (value: string) => new Date(Date.parse(value) + 8 * 3_600_000).toISOString().slice(0, 10);
  await page.getByLabel("分析开始日期", { exact: true }).fill(beijingDay(fixture.pairFrom));
  await page.getByLabel("分析结束日期", { exact: true }).fill(beijingDay(new Date(Date.parse(fixture.pairTo) - 1).toISOString()));
  await page.getByRole("button", { name: "查询学情", exact: true }).click();
  await metrics(page, { assigned: 2, submitted: 2, pending: 0, graded: 2, averageRate: 70 });
  await expect(subject).toBeHidden();
  const query = new URL(page.url()).searchParams;
  expect(Date.parse(query.get("from")!)).toBe(Date.parse(fixture.pairFrom));
  expect(Date.parse(query.get("to")!)).toBe(Date.parse(fixture.pairTo));
  await toggle.click();
  await chooseSubject(subject, "数学");
  await page.getByRole("button", { name: "查询学情", exact: true }).click();
  await expect(page.getByTestId("student-metric-assigned")).toHaveText("0");
  await expect(page.getByTestId("student-metric-average")).toHaveText("—");
  await expect(page.getByTestId("live-student-analysis")).toContainText("暂无完整已阅答卷");
  await page.reload();
  await expect(subject).toBeHidden();
  await toggle.click();
  await expect(subject).toContainText("数学");
  await page.goto(profilePath({ subject: "" }));
  await expect(subject).toBeVisible();
});

test("薄弱考点直接显示原题，分层成绩表与导图仍可联动", async ({ page }) => {
  await login(page);
  let reads = 0;
  page.on("request", request => { if (new URL(request.url()).pathname === endpoint()) reads++; });
  await page.goto(profilePath({ page: "2" }));
  await metrics(page);
  const panel = page.getByTestId("student-learning-knowledge");
  const data = await analysis(page, { page: "2" });
  const before = reads;
  const point = data.knowledge.find((row: any) => row.nodeId === fixture.pointB);
  const lesson = data.knowledge.find((row: any) => row.nodeId === point.parentId);
  const unit = data.knowledge.find((row: any) => row.nodeId === lesson.parentId);
  const book = data.knowledge.find((row: any) => row.nodeId === unit.parentId);
  const unitRow = knowledgeRow(panel, "unit", unit.nodeId);
  const lessonRow = knowledgeRow(panel, "lesson", lesson.nodeId);
  const pointRow = knowledgeRow(panel, "point", point.nodeId);
  await expect(panel.getByRole("table", { name: "分层成绩表", exact: true })).toBeVisible();
  await expect(panel.locator('[data-kind="unit"]')).toHaveCount(data.knowledge.filter((row: any) => row.nodeType === "unit").length);
  await expect(panel.locator('[data-kind="lesson"], [data-kind="point"]')).toHaveCount(0);
  await expect(page.getByTestId("student-knowledge-map")).toHaveCount(0);
  await expect(unitRow).toContainText(unit.rate + "%");
  await expect(knowledgeToggle(unitRow)).toHaveAttribute("aria-expanded", "false");
  await knowledgeToggle(unitRow).click();
  await expect(knowledgeToggle(unitRow)).toHaveAttribute("aria-expanded", "true");
  await expect(lessonRow).toBeVisible();
  await expect(pointRow).toHaveCount(0);
  await expect(knowledgeToggle(lessonRow)).toHaveAttribute("aria-expanded", "false");
  await knowledgeToggle(lessonRow).click();
  await expect(knowledgeToggle(lessonRow)).toHaveAttribute("aria-expanded", "true");
  await expect(pointRow).toBeVisible();
  await knowledgeToggle(unitRow).click();
  await expect(lessonRow).toHaveCount(0);
  await expect(pointRow).toHaveCount(0);

  const originalURL = page.url();
  const weakPoint = page.getByTestId("student-review-point").filter({ hasText: point.name });
  await weakPoint.click();
  const pointDrawer = page.getByRole("dialog", { name: "考点作答记录", exact: true });
  const detail = pointDrawer.getByTestId("student-point-answer-detail");
  await expect(pointDrawer).toContainText(point.name);
  await expect(detail).toContainText("保留题干原文与换行");
  await expect(detail).toContainText(/2\s*\/\s*5\s*分/);
  await expect(page).toHaveURL(originalURL);
  await page.keyboard.press("Escape");
  await expect(pointDrawer).toBeHidden();
  await expect(page).toHaveURL(originalURL);
  await expect(weakPoint).toBeInViewport();
  await expect(knowledgeToggle(unitRow)).toHaveAttribute("aria-expanded", "false");
  await expect(pointRow).toHaveCount(0);

  await knowledgeToggle(unitRow).click();
  await expect(knowledgeToggle(lessonRow)).toHaveAttribute("aria-expanded", "true");
  await knowledgeToggle(pointRow).click();
  await expect(pointDrawer).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(pointDrawer).toBeHidden();
  await expect(knowledgeToggle(unitRow)).toHaveAttribute("aria-expanded", "true");
  await expect(knowledgeToggle(lessonRow)).toHaveAttribute("aria-expanded", "true");
  await expect(pointRow).toHaveAttribute("data-selected", "true");
  await expect(pointRow).toContainText(point.rate + "%");
  await expect(pointRow.getByRole("cell").last()).toHaveText(String(point.answerCount));
  await expect.poll(() => new URL(page.url()).searchParams.get("knowledgeNode")).toBe(point.nodeId);
  expect(new URL(page.url()).searchParams.get("page")).toBe("2");
  await expect(panel).toContainText("历史未归类1题次");

  const dialog = await openKnowledgeMap(page);
  const map = dialog.getByRole("region", { name: "横向知识导图" });
  await expect(map.getByText("科学 · " + book.name, { exact: true })).toBeVisible();
  const horizontalOrder = [];
  for (const node of [book, unit, lesson, point]) {
    const row = map.locator('[data-node-id="' + node.nodeId + '"]');
    await expect(row).toHaveAttribute("aria-pressed", "true");
    await expect(row).toContainText(node.rate + "%");
    await expect(row).toContainText(node.answerCount + " 题次");
    await expect(row).toHaveAttribute("data-tone", /^(strong|steady|fair|low)$/);
    horizontalOrder.push((await row.boundingBox())!.x);
  }
  expect(horizontalOrder).toEqual([...horizontalOrder].sort((a, b) => a - b));
  await closeKnowledgeMap(page, dialog);
  expect(reads).toBe(before);
});

test("旧知识点书签恢复分层表，弹窗导图支持缩放拖动及册书切换", async ({ page }) => {
  await login(page);
  const id = (kind: number, index: number) => `a${kind}000000-0000-4000-8000-${String(index).padStart(12, "0")}`;
  await page.route(`**/api/v1/teacher/learning/students/${fixture.studentId}?**`, async route => {
    const response = await route.fetch();
    const data = await response.json();
    const book = data.knowledge.find((row: any) => row.nodeType === "book");
    const unit = data.knowledge.find((row: any) => row.nodeType === "unit");
    const lesson = data.knowledge.find((row: any) => row.nodeType === "lesson");
    const point = data.knowledge.find((row: any) => row.nodeId === fixture.pointB);
    for (let index = 1; index <= 20; index++) {
      data.knowledge.push(
        { ...unit, nodeId: id(1, index), name: `容量单元${index}`, sortOrder: index + 1 },
        { ...lesson, nodeId: id(2, index), parentId: id(1, index), name: `容量课时${index}`, sortOrder: 1 },
        { ...point, nodeId: id(3, index), parentId: id(2, index), name: `容量知识点${index}`, sortOrder: 1 },
      );
    }
    data.knowledge.push(
      { ...book, nodeId: id(0, 21), name: "另一册教材", sortOrder: book.sortOrder + 1 },
      { ...unit, nodeId: id(1, 21), parentId: id(0, 21), name: "另一册单元" },
      { ...lesson, nodeId: id(2, 21), parentId: id(1, 21), name: "另一册课时" },
      { ...point, nodeId: id(3, 21), parentId: id(2, 21), name: "另一册考点" },
    );
    await route.fulfill({ response, json: data });
  });
  await page.goto(profilePath({ page: "2", knowledgeView: "point", knowledgePage: "2" }));
  await metrics(page);
  const review = page.getByTestId("student-review-focus");
  await expect(review.getByTestId("student-review-point")).toHaveCount(10);
  const reviewBox = (await review.boundingBox())!;
  const recentBox = (await page.getByTestId("student-recent-results").boundingBox())!;
  expect(reviewBox.height).toBeGreaterThan(430);
  expect(reviewBox.height).toBeLessThan(640);
  expect(Math.abs(reviewBox.y + reviewBox.height - recentBox.y - recentBox.height)).toBeLessThan(2);
  expect((await page.getByTestId("student-learning-trend").boundingBox())!.height).toBeGreaterThan(300);
  await review.getByTestId("student-review-point").last().scrollIntoViewIfNeeded();
  await expect(review.getByTestId("student-review-point").last()).toBeInViewport();
  const panel = page.getByTestId("student-learning-knowledge");
  const tableScroll = panel.getByTestId("student-knowledge-table-scroll");
  await expect(tableScroll).toBeVisible();
  const tableHeight = (await tableScroll.boundingBox())!.height;
  expect(tableHeight).toBeGreaterThan(480);
  expect(tableHeight).toBeLessThanOrEqual(640);
  const row = (kind: "unit" | "lesson" | "point", index: number) => knowledgeRow(panel, kind, id({ unit: 1, lesson: 2, point: 3 }[kind], index));
  await expect(row("point", 19)).toHaveAttribute("data-selected", "true");
  await expect(knowledgeToggle(row("unit", 19))).toHaveAttribute("aria-expanded", "true");
  await expect(knowledgeToggle(row("lesson", 19))).toHaveAttribute("aria-expanded", "true");
  await expect(row("point", 1)).toHaveCount(0);
  await expect(row("point", 21)).toHaveCount(0);
  await expect(page.getByTestId("student-knowledge-map")).toHaveCount(0);

  const dialog = await openKnowledgeMap(page);
  const map = dialog.getByTestId("student-knowledge-map");
  const node = (kind: number, index: number) => map.locator('[data-node-id="' + id(kind, index) + '"]');
  await expect(node(3, 19)).toHaveAttribute("aria-pressed", "true");
  await expect(node(3, 1)).toHaveCount(1);
  await expect(node(3, 21)).toHaveCount(1);
  await map.scrollIntoViewIfNeeded();
  const area = (await map.boundingBox())!;
  const initialWidth = (await node(3, 19).boundingBox())!.width;
  const pointer = { x: area.x + area.width / 2, y: area.y + area.height / 2 };
  await page.mouse.move(pointer.x, pointer.y);
  await page.mouse.wheel(0, -240);
  await expect.poll(async () => (await node(3, 19).boundingBox())!.width).toBeGreaterThan(initialWidth);
  const scrollBefore = await map.evaluate(element => element.scrollTop);
  await page.mouse.down();
  await page.mouse.move(pointer.x, pointer.y + (scrollBefore >= 100 ? 80 : -80), { steps: 4 });
  await page.mouse.up();
  await expect.poll(() => map.evaluate(element => element.scrollTop)).not.toBe(scrollBefore);
  expect(new URL(page.url()).searchParams.get("knowledgeNode")).toBeNull();
  await node(1, 20).click();
  await expect(node(1, 20)).toHaveAttribute("aria-pressed", "true");
  await node(3, 20).click();
  const pointDrawer = page.getByRole("dialog", { name: "考点作答记录", exact: true });
  await expect(pointDrawer).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(pointDrawer).toBeHidden();
  await expect(dialog).toBeVisible();
  await expect(node(2, 20)).toHaveAttribute("aria-pressed", "true");
  await expect(node(3, 20)).toHaveAttribute("aria-pressed", "true");
  expect(new URL(page.url()).searchParams.get("page")).toBe("2");
  expect(new URL(page.url()).searchParams.get("knowledgeNode")).toBe(id(3, 20));
  await closeKnowledgeMap(page, dialog);
  await expect(row("point", 20)).toHaveAttribute("data-selected", "true");
  await page.reload();
  await expect(row("point", 20)).toHaveAttribute("data-selected", "true");
  await expect(page.getByTestId("student-knowledge-map")).toHaveCount(0);
  await openKnowledgeMap(page);
  await expect(node(3, 20)).toHaveAttribute("aria-pressed", "true");
  await dialog.getByRole("combobox", { name: "册书", exact: true }).selectOption(id(0, 21));
  await expect(node(3, 21)).toHaveCount(1);
  await expect(node(3, 20)).toHaveCount(0);
});

test("学生答卷核查只读不写评分、不清草稿，越范围深链不展示旧答案", async ({ page }) => {
  await login(page);
  const before = await answer(page, fixture.partialTask, fixture.pendingAnswer);
  expect(before.gradingDraft).not.toBeNull();
  let writes = 0;
  page.on("request", request => { if (["PUT", "DELETE"].includes(request.method()) && /\/(grade|grading-draft)(\?|$)/.test(request.url())) writes++; });
  await page.goto(profilePath({ page: "2", taskId: fixture.partialTask, answerId: fixture.pendingAnswer }));
  const drawer = page.getByTestId("student-answer-inspector");
  await expect(drawer).toContainText("学生作答");
  await expect(drawer).toContainText("参考答案");
  await expect(drawer).toContainText("正式得分：待阅");
  await expect(drawer).toContainText("本题另有评分草稿");
  const tiles = drawer.getByRole("navigation", { name: "答卷题号" });
  await expect(tiles).toHaveCSS("grid-template-columns", /^(?:[\d.]+px ){3}[\d.]+px$/);
  const pendingTile = tiles.getByRole("button", { name: "核查第2题", exact: true });
  await expect(pendingTile).toHaveAttribute("data-status", "pending");
  await expect(pendingTile).toHaveAccessibleDescription("待阅");
  await expect(pendingTile).toHaveAttribute("aria-current", "true");
  await drawer.getByRole("checkbox", { name: "只看失分题" }).check();
  await expect(drawer.getByRole("button", { name: "核查第2题", exact: true })).toHaveCount(0);
  await expect(drawer.getByRole("button", { name: "核查第1题", exact: true })).toHaveAttribute("data-status", "partial");
  await expect(drawer.getByRole("heading", { name: "评分说明", exact: true })).toBeVisible();
  await expect(drawer.getByRole("group", { name: "本题得分", exact: true })).toHaveCount(0);
  await expect(drawer.getByRole("button", { name: "确认评分", exact: true })).toHaveCount(0);
  await expect(drawer.getByRole("link", { name: "进入阅卷", exact: true })).toBeVisible();
  await page.screenshot({ path: "artifacts/student-analysis/read-only-inspector-1440.png", fullPage: true, animations: "disabled" });
  const after = await answer(page, fixture.partialTask, fixture.pendingAnswer);
  expect(after.version).toBe(before.version);
  expect(after.gradingDraft).toEqual(before.gradingDraft);
  expect(writes).toBe(0);
  await page.goto(profilePath({ taskId: fixture.partialTask, answerId: fixture.pendingAnswer }));
  await expect(drawer).toContainText("该答卷不在当前任务页");
  await expect(drawer.getByRole("link", { name: "进入阅卷", exact: true })).toHaveCount(0);
});

test("教师间与学生权限隔离；刷新失败保留已读结果并可重试", async ({ page, browser }) => {
  await login(page);
  await page.goto(profilePath());
  await metrics(page);
  let fail = true;
  await page.route(`**/api/v1/teacher/learning/students/${fixture.studentId}?**`, async route => {
    if (fail) await route.abort("failed"); else await route.continue();
  });
  await page.getByRole("button", { name: "刷新学生分析", exact: true }).click();
  const savedResult = page.getByText(/显示上次结果/);
  await expect(savedResult).toBeVisible();
  await metrics(page);
  fail = false;
  await page.getByRole("button", { name: "重试读取学生分析", exact: true }).click();
  await expect(savedResult).toHaveCount(0);
  await metrics(page);
  for (const credentials of [otherTeacher, student]) {
    const context = await browser.newContext({ baseURL });
    const other = await context.newPage();
    await login(other, credentials);
    const response = await other.request.get(`${endpoint()}?${new URLSearchParams({ subject: "科学", from: fixture.from, to: fixture.to })}`);
    expect(response.status()).toBe(credentials === student ? 403 : 200);
    if (credentials === otherTeacher) {
      const data = await response.json();
      expect(data.stats).toMatchObject({ assigned: 1, graded: 1, averageRate: 99 });
      expect(data.items.map((item: any) => item.taskId)).toEqual([fixture.otherTask]);
      expect((await other.request.get(`${endpoint(fixture.currentOnlyId)}?subject=科学&from=${encodeURIComponent(fixture.from)}&to=${encodeURIComponent(fixture.to)}`)).status()).toBe(404);
    } else {
      await other.goto(profilePath());
      await expect(other).toHaveURL(/\/live\/student\/tasks/);
      await expect(other.getByTestId("live-student-analysis")).toHaveCount(0);
    }
    await context.close();
  }
});

test("同标签跨窗口换人丢弃迟到学生分析响应，不残留甲教师统计", async ({ page, context }) => {
  await login(page);
  await page.goto(profilePath());
  await metrics(page);
  let release!: () => void, started!: () => void, finished!: () => void;
  const pending = new Promise<void>(resolve => { release = resolve; });
  const began = new Promise<void>(resolve => { started = resolve; });
  const complete = new Promise<void>(resolve => { finished = resolve; });
  let once = true;
  await page.route(`**/api/v1/teacher/learning/students/${fixture.studentId}?**`, async route => {
    if (!once) { await route.continue(); return; }
    once = false;
    const response = await route.fetch(); started(); await pending;
    try { await route.fulfill({ response }); } catch { /* Old identity request was deliberately canceled. */ }
    finally { finished(); }
  });
  await page.getByRole("button", { name: "刷新学生分析", exact: true }).click();
  await began;
  const me = await (await page.request.get("/api/v1/me")).json();
  const logout = await page.request.post("/api/v1/auth/logout", { headers: { Origin: baseURL, "X-CSRF-Token": me.csrfToken } });
  expect(logout.status()).toBe(200);
  const other = await context.newPage();
  await login(other, otherTeacher);
  await other.evaluate(() => { const channel = new BroadcastChannel("qingjuan-live-session"); channel.postMessage({ type: "session-changed", reason: "login" }); channel.close(); });
  await expect(page.getByTestId("live-identity")).toContainText("验证教师乙");
  await expect(page.getByTestId("student-metric-assigned")).toHaveText("1");
  release(); await complete;
  await expect(page.getByTestId("student-metric-average")).toHaveText("99%");
  await expect(page.getByTestId("student-learning-tasks")).not.toContainText("90分历史任务");
  await expect(page.getByTestId("student-answer-inspector")).toHaveCount(0);
});

test("桌面四个模块上下对齐，窄屏依次纵排，弹窗导图首次可见册书", async ({ page }) => {
  await login(page);
  await page.goto(profilePath({ page: "2" }));
  const recent = page.getByTestId("student-recent-results");
  const review = page.getByTestId("student-review-focus");
  const panel = page.getByTestId("student-learning-knowledge");
  const taskDetails = page.getByTestId("student-learning-tasks");
  for (const [width, height] of [[1280, 720], [1440, 900], [1920, 1080]]) {
    await page.setViewportSize({ width: width!, height: height! });
    await metrics(page);
    for (const compact of [false, true]) {
      await sidebar(page, compact);
      await expect(panel.locator('[data-kind="unit"]').first()).toBeVisible();
      await expect(page.getByTestId("student-knowledge-map")).toHaveCount(0);
      const recentBox = (await recent.boundingBox())!;
      const reviewBox = (await review.boundingBox())!;
      const knowledgeBox = (await panel.boundingBox())!;
      const taskBox = (await taskDetails.boundingBox())!;
      expect(Math.abs(recentBox.y - reviewBox.y)).toBeLessThan(2);
      expect(knowledgeBox.x + knowledgeBox.width).toBeLessThan(taskBox.x);
      expect(Math.abs(knowledgeBox.y - taskBox.y)).toBeLessThan(2);
      expect(Math.abs(knowledgeBox.y + knowledgeBox.height - taskBox.y - taskBox.height)).toBeLessThan(2);
      expect(knowledgeBox.width).toBeGreaterThan(taskBox.width);
      expect(recentBox.y + recentBox.height).toBeLessThan(knowledgeBox.y);
      for (const [upper, lower] of [[recentBox, knowledgeBox], [reviewBox, taskBox]]) {
        expect(Math.abs(upper!.x - lower!.x)).toBeLessThan(2);
        expect(Math.abs(upper!.width - lower!.width)).toBeLessThan(2);
      }
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      await expect(page.getByRole("button", { name: "刷新学生分析", exact: true })).toBeVisible();
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.screenshot({ path: `artifacts/student-analysis/profile-${width}-${compact ? "compact" : "expanded"}-performance.png`, fullPage: true, animations: "disabled" });
      const dialog = await openKnowledgeMap(page);
      const map = dialog.getByTestId("student-knowledge-map");
      await expect.poll(() => map.evaluate(element =>
        element.querySelector(".map-track")!.getBoundingClientRect().width <= element.clientWidth + 1,
      )).toBe(true);
      await closeKnowledgeMap(page, dialog);
    }
  }
  for (const width of [920, 390, 320]) {
    await page.setViewportSize({ width, height: 900 });
    const modules = [recent, review, panel, taskDetails];
    await expect.poll(async () => {
      const boxes = await Promise.all(modules.map(module => module.boundingBox()));
      return boxes.every((box, index) => {
        if (!box || box.x < 0 || box.x + box.width > width + 1) return false;
        const previous = boxes[index - 1];
        return !previous || previous.y + previous.height < box.y && Math.abs(previous.x - box.x) < 2 && Math.abs(previous.width - box.width) < 2;
      });
    }).toBe(true);
  }
  await page.setViewportSize({ width: 920, height: 900 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  const dialog = await openKnowledgeMap(page);
  const map = dialog.getByTestId("student-knowledge-map");
  await expect.poll(() => map.evaluate(element => {
    const book = element.querySelector('[data-testid="student-knowledge-book"] [data-node-id]')!;
    const canvas = element.getBoundingClientRect(), node = book.getBoundingClientRect();
    return element.scrollTop === 0 && node.top >= canvas.top && node.bottom <= canvas.bottom;
  })).toBe(true);
  await closeKnowledgeMap(page, dialog);
});

test("核查进入阅卷，草稿离页保护与安全回跳保留位置并刷新正式统计", async ({ page }) => {
  await login(page);
  const original = { page: "2", knowledgeView: "point", knowledgePage: "1", knowledgeNode: fixture.pointB, taskId: fixture.task90, answerId: fixture.answer90 };
  await page.goto(profilePath(original));
  const drawer = page.getByTestId("student-answer-inspector");
  await expect(drawer).toContainText("90 / 100分");
  await expect(drawer.getByRole("heading", { name: "题目", exact: true })).toBeVisible();
  await expect(drawer).toContainText("先核对作答中的关键观察，再对照评分依据。");
  await drawer.getByRole("link", { name: "进入阅卷", exact: true }).click();
  await expect(page).toHaveURL(/\/grading\?/);
  await page.getByLabel("教师评语", { exact: true }).fill("保留草稿后返回学生分析");
  await expect(page.locator(".grading-actionbar")).toContainText("草稿已保存至服务器");
  await page.getByRole("button", { name: "返回学生分析", exact: true }).click();
  await expect(page.getByRole("dialog")).toContainText("本题还有评分草稿");
  await page.getByRole("dialog").getByRole("button", { name: "取消", exact: true }).click();
  await expect(page).toHaveURL(/\/grading\?/);
  await page.getByRole("button", { name: "返回学生分析", exact: true }).click();
  await page.getByRole("dialog").getByRole("button", { name: "保存草稿后切换", exact: true }).click();
  await expect(drawer).toContainText("90 / 100分");
  await metrics(page);
  for (const [key, value] of Object.entries(original)) expect(new URL(page.url()).searchParams.get(key)).toBe(value);
  await drawer.getByRole("link", { name: "进入阅卷", exact: true }).click();
  const picker = page.getByRole("group", { name: "本题得分", exact: true });
  await picker.getByRole("radio", { name: "0分", exact: true }).check();
  await page.getByRole("button", { name: "确认评分", exact: true }).click();
  await expect(page.getByTestId("live-grading-answer")).toContainText("0分 · 已阅");
  await page.getByRole("button", { name: "返回学生分析", exact: true }).click();
  await expect(drawer).toContainText("0 / 100分");
  await metrics(page, { ...fixture.expected, averageRate: 16.67 });
  const saved = await answer(page, fixture.task90, fixture.answer90);
  expect(saved.score).toBe(0);
  expect(saved.gradingDraft).toBeNull();
});
