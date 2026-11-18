import { test, expect, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";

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

test("学情学生主入口、真实候选分页与历史身份隔离，无任务学生仍可选择", async ({ page }) => {
  await login(page);
  await page.getByRole("navigation", { name: "真实服务导航", exact: true }).getByRole("link", { name: "学情分析", exact: true }).click();
  await page.getByRole("navigation", { name: "学情分析分区", exact: true }).getByRole("link", { name: "学生分析", exact: true }).click();
  const list = page.getByTestId("live-learning-students");
  await expect(list).toBeVisible();
  await expect(list.getByRole("link", { name: "查看学生分析", exact: true })).toHaveCount(20);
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
  await list.getByLabel("第 2 页", { exact: true }).click();
  await expect(page).toHaveURL(/page=2/);
  await expect(list.getByRole("link", { name: "查看学生分析", exact: true })).toHaveCount(5);
  const classroom = all.classes.find((item: any) => item.classId === fixture.classId);
  await page.getByRole("combobox", { name: "关联班级", exact: true }).press("Enter");
  await page.getByRole("option").filter({ hasText: `${classroom.name} · ${classroom.schoolYear}` }).click();
  await page.getByRole("button", { name: "查询学生", exact: true }).click();
  expect(new URL(page.url()).searchParams.get("classId")).toBe(fixture.classId);
  expect(new URL(page.url()).searchParams.get("page")).toBe("1");
  await expect(list).toContainText("共 24 条");
  await page.getByLabel("学生姓名学号", { exact: true }).fill(fixture.studentNumber);
  await page.getByRole("button", { name: "查询学生", exact: true }).click();
  await expect(list.getByRole("link", { name: "查看学生分析", exact: true })).toHaveCount(1);
  await list.getByRole("link", { name: "查看学生分析", exact: true }).click();
  await expect(page.getByTestId("live-student-analysis")).toBeVisible();
  await metrics(page);
  await page.getByRole("link", { name: "返回学生选择", exact: false }).click();
  await expect(page.getByLabel("学生姓名学号", { exact: true })).toHaveValue(fixture.studentNumber);
  await page.goto(profilePath({}, fixture.currentOnlyId));
  await expect(page.getByTestId("student-metric-assigned")).toHaveText("0");
  await expect(page.getByTestId("student-metric-average")).toHaveText("—");
});

test("全范围汇总与知识点不受明细分页影响，待阅留空而正式零分为零", async ({ page }) => {
  await login(page);
  await page.goto(profilePath());
  await metrics(page);
  const first = await analysis(page);
  expect(first.stats).toEqual(fixture.expected);
  expect(first.knowledgeCoverage).toEqual(fixture.coverage);
  expect(first.items).toHaveLength(20);
  expect(first.items.every((row: any) => row.scoreRate === null)).toBe(true);
  await expect(page.getByTestId("student-learning-trend")).toHaveAttribute("data-score-rates", JSON.stringify(Array(20).fill(null)));
  const pointA = first.knowledge.find((row: any) => row.nodeId === fixture.pointA);
  const pointB = first.knowledge.find((row: any) => row.nodeId === fixture.pointB);
  expect(pointA).toMatchObject({ rate: 81.6, scoreSum: 102, fullScoreSum: 125, answerCount: 3, taskCount: 3 });
  expect(pointB).toMatchObject({ rate: 40, scoreSum: 2, fullScoreSum: 5, answerCount: 1, taskCount: 1 });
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
  await expect(page.getByTestId("student-learning-trend")).toHaveAttribute("data-score-rates", "[90,50,0,null]");
  await page.screenshot({ path: "artifacts/student-analysis/profile-page2-1440.png", fullPage: true, animations: "disabled" });
});

test("学科与北京时间日期筛选按发布时间，90与50得分率等权得到70", async ({ page }) => {
  await login(page);
  await page.goto(profilePath());
  const beijingDay = (value: string) => new Date(Date.parse(value) + 8 * 3_600_000).toISOString().slice(0, 10);
  await page.getByLabel("分析开始日期", { exact: true }).fill(beijingDay(fixture.pairFrom));
  await page.getByLabel("分析结束日期", { exact: true }).fill(beijingDay(new Date(Date.parse(fixture.pairTo) - 1).toISOString()));
  await page.getByRole("button", { name: "查询学情", exact: true }).click();
  await metrics(page, { assigned: 2, submitted: 2, pending: 0, graded: 2, averageRate: 70 });
  const query = new URL(page.url()).searchParams;
  expect(Date.parse(query.get("from")!)).toBe(Date.parse(fixture.pairFrom));
  expect(Date.parse(query.get("to")!)).toBe(Date.parse(fixture.pairTo));
  await page.getByLabel("分析学科", { exact: true }).fill("数学");
  await page.getByRole("button", { name: "查询学情", exact: true }).click();
  await expect(page.getByTestId("student-metric-assigned")).toHaveText("0");
  await expect(page.getByTestId("student-metric-average")).toHaveText("—");
  await expect(page.getByTestId("live-student-analysis")).toContainText("暂无完整已阅答卷");
  await page.reload();
  await expect(page.getByLabel("分析学科", { exact: true })).toHaveValue("数学");
});

test("单元、课时和知识点分别展示服务器去重统计，切换不重读分析或改变任务分页", async ({ page }) => {
  await login(page);
  let reads = 0;
  page.on("request", request => { if (new URL(request.url()).pathname === endpoint()) reads++; });
  await page.goto(profilePath({ page: "2" }));
  await metrics(page);
  const panel = page.getByTestId("student-learning-knowledge");
  const data = await analysis(page, { page: "2" });
  const before = reads;
  for (const [view, label, title] of [["unit", "单元表现", "单元得分表现"], ["lesson", "课时表现", "课时得分表现"], ["point", "知识点表现", "知识点得分表现"]]) {
    await panel.getByRole("tab", { name: label!, exact: true }).click();
    await expect(panel.getByRole("heading", { name: title!, exact: true })).toBeVisible();
    const rows = data.knowledge.filter((row: any) => row.nodeType === view);
    const table = panel.locator(`[aria-label="${title!.replace("表现", "明细")}"]`);
    await expect(table.locator(".el-table__body-wrapper .el-table__row")).toHaveCount(rows.length);
    for (const row of rows) {
      const displayed = table.locator(".el-table__row").filter({ has: page.locator(`[data-node-id="${row.nodeId}"]`) });
      await expect(displayed).toContainText(`${row.scoreSum} / ${row.fullScoreSum}`);
      await expect(displayed).toContainText(`${row.rate}%`);
    }
    expect(new URL(page.url()).searchParams.get("page")).toBe("2");
    await metrics(page);
  }
  expect(new URL(page.url()).searchParams.get("knowledgeView")).toBe("point");
  expect(reads).toBe(before);
  await expect(panel).toContainText("历史未归类1题次");
});

test("目录先分层再按20项分组，切换重置分组且刷新恢复课时位置", async ({ page }) => {
  await login(page);
  await page.route(`**/api/v1/teacher/learning/students/${fixture.studentId}?**`, async route => {
    const response = await route.fetch();
    const data = await response.json();
    const unit = data.knowledge.find((row: any) => row.nodeType === "unit");
    const lesson = data.knowledge.find((row: any) => row.nodeType === "lesson");
    const point = data.knowledge.find((row: any) => row.nodeType === "point");
    const id = (kind: number, index: number) => `a${kind}000000-0000-4000-8000-${String(index).padStart(12, "0")}`;
    for (let index = 1; index <= 20; index++) {
      data.knowledge.push(
        { ...unit, nodeId: id(1, index), name: `容量单元${index}`, sortOrder: index + 1 },
        { ...lesson, nodeId: id(2, index), parentId: id(1, index), name: `容量课时${index}`, sortOrder: 1 },
        { ...point, nodeId: id(3, index), parentId: id(2, index), name: `容量知识点${index}`, sortOrder: 1 },
      );
    }
    await route.fulfill({ response, json: data });
  });
  await page.goto(profilePath({ page: "2", knowledgeView: "point", knowledgePage: "2" }));
  await metrics(page);
  const panel = page.getByTestId("student-learning-knowledge");
  await expect(panel.getByRole("tab", { name: "知识点表现", exact: true })).toHaveAttribute("aria-selected", "true");
  await expect(panel.locator('[aria-label="知识点得分明细"] .el-table__body-wrapper .el-table__row')).toHaveCount(2);
  await panel.getByRole("tab", { name: "课时表现", exact: true }).click();
  await expect.poll(() => new URL(page.url()).searchParams.get("knowledgePage")).toBe("1");
  await expect(panel.locator('[aria-label="课时得分明细"] .el-table__body-wrapper .el-table__row')).toHaveCount(20);
  await panel.getByLabel("第 2 页", { exact: true }).click();
  await expect(panel.locator('[aria-label="课时得分明细"] .el-table__body-wrapper .el-table__row')).toHaveCount(1);
  expect(new URL(page.url()).searchParams.get("page")).toBe("2");
  await page.reload();
  await metrics(page);
  await expect(panel.getByRole("tab", { name: "课时表现", exact: true })).toHaveAttribute("aria-selected", "true");
  await expect(panel.locator('[aria-label="课时得分明细"] .el-table__body-wrapper .el-table__row')).toHaveCount(1);
  expect(new URL(page.url()).searchParams.get("knowledgePage")).toBe("2");
  await panel.getByRole("tab", { name: "单元表现", exact: true }).click();
  await expect(panel.locator('[aria-label="单元得分明细"] .el-table__body-wrapper .el-table__row')).toHaveCount(20);
  expect(new URL(page.url()).searchParams.get("knowledgePage")).toBe("1");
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
  await expect(page.getByTestId("live-student-analysis")).toContainText("当前保留上次结果");
  await metrics(page);
  fail = false;
  await page.getByRole("button", { name: "重试读取学生分析", exact: true }).click();
  await expect(page.getByText("当前保留上次结果", { exact: true })).toHaveCount(0);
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

test("三个桌面尺寸及侧栏展开折叠下局部表格滚动，筛选与刷新可操作", async ({ page }) => {
  await login(page);
  await page.goto(profilePath({ page: "2" }));
  for (const [width, height] of [[1280, 720], [1440, 900], [1920, 1080]]) {
    await page.setViewportSize({ width: width!, height: height! });
    await metrics(page);
    for (const compact of [false, true]) {
      await sidebar(page, compact);
      for (const [view, label] of [["unit", "单元表现"], ["lesson", "课时表现"], ["point", "知识点表现"]]) {
        await page.getByTestId("student-learning-knowledge").getByRole("tab", { name: label!, exact: true }).click();
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
        await expect(page.getByRole("button", { name: "刷新学生分析", exact: true })).toBeVisible();
        await page.evaluate(() => window.scrollTo(0, 0));
        await page.screenshot({ path: `artifacts/student-analysis/profile-${width}-${compact ? "compact" : "expanded"}-${view}.png`, fullPage: true, animations: "disabled" });
      }
    }
  }
});

test("核查进入阅卷，草稿离页保护与安全回跳保留位置并刷新正式统计", async ({ page }) => {
  await login(page);
  const original = { page: "2", knowledgeView: "point", knowledgePage: "1", taskId: fixture.task90, answerId: fixture.answer90 };
  await page.goto(profilePath(original));
  const drawer = page.getByTestId("student-answer-inspector");
  await expect(drawer).toContainText("90 / 100分");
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
