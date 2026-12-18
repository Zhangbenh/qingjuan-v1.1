import { test, expect, type Page } from "@playwright/test";
import { chooseSubject } from "./subject-select";
import { mkdirSync } from "node:fs";
import type { TaskDetail } from "../src/live/tasks/types";

mkdirSync("artifacts/learning-entry", { recursive: true });
const baseURL = process.env.QINGJUAN_E2E_BASE_URL || "http://127.0.0.1:5180";
const raw = process.env.QINGJUAN_E2E_ANALYTICS_FIXTURE;
const fixture = raw ? JSON.parse(raw) : {};
const teacher = { login: process.env.QINGJUAN_E2E_TEACHER_A_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_A_PASSWORD };
const otherTeacher = { login: process.env.QINGJUAN_E2E_TEACHER_B_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_B_PASSWORD };
const student = { login: process.env.QINGJUAN_E2E_STUDENT_LOGIN, password: process.env.QINGJUAN_E2E_STUDENT_PASSWORD };
test.skip(process.env.QINGJUAN_E2E_DISPOSABLE !== "1" || !raw || ![teacher, otherTeacher, student].every(account => account.login && account.password), "学情入口只使用隔离数据库和虚构账号");
test.setTimeout(90_000);
const listPath = (query: Record<string, string> = {}) => `/live/teacher/learning/tasks?${new URLSearchParams(query)}`;
const analysisPath = (query: Record<string, string> = {}, id = fixture.taskId) => `/live/teacher/tasks/${id}/analysis?${new URLSearchParams(query)}`;
async function login(page: Page, account = teacher) {
  await page.goto("/live/login");
  await page.getByLabel("账号", { exact: true }).fill(account.login!);
  await page.getByLabel("密码", { exact: true }).fill(account.password!);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page.getByTestId("live-identity")).toBeVisible();
}
async function task(page: Page, id = fixture.taskId): Promise<TaskDetail> {
  const response = await page.request.get(`/api/v1/teacher/tasks/${id}`);
  expect(response.status()).toBe(200);
  return response.json();
}
async function findMatrix(page: Page) {
  const matrix = page.getByTestId("live-analysis-matrix");
  await expect(matrix).toBeVisible();
  return matrix;
}
async function activeLearning(page: Page) {
  const nav = page.getByRole("navigation", { name: "真实服务导航", exact: true });
  await expect(nav.getByRole("link", { name: "学情分析", exact: true })).toHaveAttribute("aria-current", "page");
  await expect(nav.getByRole("link", { name: "试卷任务", exact: true })).not.toHaveAttribute("aria-current", "page");
  await expect(page.getByRole("navigation", { name: "当前位置", exact: true })).toContainText("学情分析");
}
async function compact(page: Page, value: boolean) {
  const button = page.getByTestId("live-sidebar-toggle");
  if (await button.getAttribute("aria-expanded") !== String(!value)) await button.click();
  await expect(button).toHaveAttribute("aria-expanded", String(!value));
  await expect.poll(async () => Math.round((await page.getByTestId("live-sidebar").boundingBox())?.width || 0)).toBe(value ? 72 : 224);
}
async function capture(page: Page, name: string) {
  await expect(page.locator(".el-loading-mask:visible")).toHaveCount(0);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: `artifacts/learning-entry/${name}-1440.png`, fullPage: true, animations: "disabled" });
}

test("学情主入口默认选择任务，学生、班级和年级分析都已开放", async ({ page }) => {
  await login(page);
  await page.getByRole("navigation", { name: "真实服务导航", exact: true }).getByRole("link", { name: "学情分析", exact: true }).click();
  await expect(page).toHaveURL(/\/live\/teacher\/learning\/tasks/);
  await expect(page.getByTestId("live-learning-task-list")).toBeVisible();
  await activeLearning(page);
  const sections = page.getByRole("navigation", { name: "学情分析分区", exact: true });
  await expect(sections.getByRole("link")).toHaveCount(4);
  let statisticalReads = 0;
  page.on("request", request => { if (/\/api\/v1\/teacher\/tasks\/[^/]+\/(analysis|results)(?:\?|$)/.test(request.url())) statisticalReads++; });
  await sections.getByRole("link", { name: "学生分析", exact: true }).click();
  await expect(page.getByTestId("live-learning-students")).toBeVisible();
  await expect(sections.getByRole("link", { name: "学生分析", exact: true })).not.toContainText("待建设");
  await activeLearning(page);
  await sections.getByRole("link", { name: "班级分析", exact: true }).click();
  await expect(page).toHaveURL(/\/live\/teacher\/learning\/classes/);
  await expect(page.getByTestId("live-class-analysis")).toBeVisible();
  await expect(sections.getByRole("link", { name: "班级分析", exact: true })).not.toContainText("待建设");
  await expect(page.getByTestId("live-learning-placeholder")).toHaveCount(0);
  await activeLearning(page);
  await sections.getByRole("link", { name: "年级分析", exact: true }).click();
  await expect(page).toHaveURL(/\/live\/teacher\/learning\/grades/);
  await expect(page.getByTestId("live-grade-analysis")).toBeVisible();
  await expect(sections.getByRole("link", { name: "年级分析", exact: true })).not.toContainText("待建设");
  await expect(page.getByTestId("live-learning-placeholder")).toHaveCount(0);
  await expect(page.getByTestId("live-learning-task-list")).toHaveCount(0);
  await activeLearning(page);
  expect(statisticalReads).toBe(0);
  await capture(page, "placeholder");
  await sections.getByRole("link", { name: "试卷分析", exact: true }).click();
  await expect(page.getByTestId("live-learning-task-list")).toBeVisible();
});

test("列表默认收起高级筛选，每次发布只有一个分析入口且不逐行查询统计", async ({ page }) => {
  await login(page);
  let statisticalReads = 0;
  page.on("request", request => { if (/\/api\/v1\/teacher\/tasks\/[^/]+\/(analysis|results)(?:\?|$)/.test(request.url())) statisticalReads++; });
  await page.goto(listPath());
  const list = page.getByTestId("live-learning-task-list");
  await expect(list).toBeVisible();
  const details = list.getByRole("link", { name: "查看分析", exact: true });
  await expect(details).toHaveCount(2);
  await expect(list.getByRole("link", { name: /^(统计概览|成绩矩阵)$/ })).toHaveCount(0);
  await expect(list.getByRole("textbox", { name: "任务关键词", exact: true })).toBeVisible();
  await expect(list.getByRole("combobox", { name: "任务班级筛选", exact: true })).toBeVisible();
  const more = list.getByRole("button", { name: /^(更多筛选|收起筛选)$/ });
  const advanced = ["任务状态筛选", "任务学科筛选", "任务学年筛选", "任务年级筛选", "任务发布时间起点", "任务发布时间终点"]
    .map(name => name === "任务学科筛选" ? list.locator(".subject-field") : list.getByLabel(name, { exact: true }));
  for (const field of advanced) await expect(field).toBeHidden();
  await more.click();
  for (const field of advanced) await expect(field).toBeVisible();
  await chooseSubject(list.locator(".subject-field"), "科学");
  await more.click();
  for (const field of advanced) await expect(field).toBeHidden();
  expect(new URL(page.url()).searchParams.has("subject")).toBe(false);
  await list.getByRole("button", { name: "查询任务", exact: true }).click();
  await expect(page).toHaveURL(url => url.searchParams.get("subject") === "科学");
  await expect(details).toHaveCount(2);
  expect(statisticalReads).toBe(0);
  const locations = await details.evaluateAll(links => links.map(link => {
    const url = new URL((link as HTMLAnchorElement).href);
    return [url.pathname, url.searchParams.get("view")];
  }));
  expect(new Set(locations.map(([pathname]) => pathname))).toEqual(new Set([`/live/teacher/tasks/${fixture.taskId}/analysis`, `/live/teacher/tasks/${fixture.otherTaskId}/analysis`]));
  expect(locations.map(([, view]) => view)).toEqual([null, null]);
  await capture(page, "tasks");
  await details.and(list.locator(`a[href*="${fixture.otherTaskId}/analysis"]`)).click();
  await expect(page.getByTestId("live-analysis-page")).toContainText("暂无完整已阅答卷");
  await activeLearning(page);
});

test("班级筛选进入分析沿用所选班级，列表仍显示整任务进度", async ({ page }) => {
  await login(page);
  const detail = await task(page), group = detail.classes.find(item => item.classId === fixture.classIds[0])!;
  await page.goto(listPath());
  await page.getByRole("textbox", { name: "任务关键词", exact: true }).fill(detail.title);
  await page.getByRole("combobox", { name: "任务班级筛选", exact: true }).press("Enter");
  await page.getByRole("option").filter({ hasText: group.name }).click();
  await page.getByRole("button", { name: "查询任务", exact: true }).click();
  const list = page.getByTestId("live-learning-task-list");
  await expect(list.getByRole("link", { name: "查看分析", exact: true })).toHaveCount(1);
  expect(new URL(page.url()).searchParams.get("classId")).toBe(group.classId);
  const { submitted, expected, graded } = detail.progress;
  await expect(list).toContainText(`已交 ${submitted}/${expected} · 已阅 ${graded}/${submitted}`);
  for (const publishedClass of detail.classes) await expect(list).toContainText(publishedClass.name);
  await list.getByRole("link", { name: "查看分析", exact: true }).click();
  await expect(page).toHaveURL(url => url.pathname.endsWith("/analysis") && !url.searchParams.has("view") && url.searchParams.get("classId") === group.classId);
  const response = await page.request.get(`/api/v1/teacher/tasks/${detail.taskId}/analysis?classId=${group.classId}`);
  expect(response.status()).toBe(200);
  const { stats } = await response.json();
  expect(stats.expected).toBe(group.expected);
  await expect(page.getByTestId("live-analysis-stats")).toHaveText(`已交 ${stats.submitted}/${group.expected} · 已阅 ${stats.graded}/${stats.submitted}`);
  const heading = page.getByTestId("live-analysis-heading");
  await expect(heading.getByRole("combobox", { name: "分析班级", exact: true })).toBeVisible();
  await expect(heading.getByText(group.name, { exact: true })).toBeVisible();
});

test("任务入口沿用班级，任务详情在分析页只读打开并保留分析位置", async ({ page }) => {
  await login(page);
  const detail = await task(page);
  const selectedClass = detail.classes.find(group => group.classId === fixture.classIds[1])!;
  await page.goto(`/live/teacher/tasks/${fixture.taskId}/overview?classId=${fixture.classIds[1]}`);
  const taskTabs = page.getByRole("navigation", { name: "本次任务页面", exact: true });
  await expect(taskTabs.getByRole("link")).toHaveCount(4);
  await expect(page.getByRole("button", { name: "结束整个任务", exact: true })).toBeVisible();
  await taskTabs.getByRole("link", { name: "分析", exact: true }).click();
  await expect(page.getByTestId("live-analysis-page")).toBeVisible();
  await activeLearning(page);
  expect(new URL(page.url()).searchParams.get("classId")).toBe(fixture.classIds[1]);
  await expect(page.getByRole("navigation", { name: "本次任务页面", exact: true })).toHaveCount(0);
  await expect(page.getByRole("navigation", { name: "学情分析分区", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "结束整个任务", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "查看任务试卷", exact: true })).toHaveCount(0);
  const heading = page.getByTestId("live-analysis-heading");
  await expect(heading.getByRole("link", { name: "进入阅卷", exact: true })).toBeVisible();
  await expect(heading.getByRole("combobox", { name: "分析班级", exact: true })).toBeVisible();
  await expect(heading.getByText(selectedClass.name, { exact: true })).toBeVisible();
  await capture(page, "analysis");
  const analysisLocation = page.url();
  const writes: string[] = [];
  page.on("request", request => {
    if (["POST", "PUT", "PATCH", "DELETE"].includes(request.method()) && new URL(request.url()).pathname.startsWith("/api/v1/teacher/tasks/")) writes.push(request.method());
  });
  await heading.getByRole("button", { name: "任务详情", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "任务详情", exact: true });
  await expect(dialog).toBeVisible();
  for (const label of ["固定接收范围", "时间设置", "任务说明"]) await expect(dialog).toContainText(label);
  for (const group of detail.classes) await expect(dialog).toContainText(group.name);
  if (detail.instructions) await expect(dialog).toContainText(detail.instructions);
  await expect(dialog.getByRole("textbox")).toHaveCount(0);
  await expect(dialog.getByRole("button", { name: "结束整个任务", exact: true })).toHaveCount(0);
  await expect(page).toHaveURL(analysisLocation);
  await dialog.screenshot({ path: "artifacts/learning-entry/analysis-task-details-1440.png", animations: "disabled" });
  await dialog.getByRole("button", { name: "关闭此对话框", exact: true }).click();
  await expect(dialog).toBeHidden();
  await expect(page).toHaveURL(analysisLocation);
  await expect(heading.getByText(selectedClass.name, { exact: true })).toBeVisible();
  await activeLearning(page);
  expect(writes).toEqual([]);
});

test("返回任务选择恢复同教师内存查询，刷新分析后无记忆则回默认列表", async ({ page }) => {
  await login(page);
  await page.goto(listPath({ page: "2", pageSize: "1", subject: "科学" }));
  const list = page.getByTestId("live-learning-task-list");
  const details = list.getByRole("link", { name: "查看分析", exact: true });
  await expect(details).toHaveCount(1);
  await details.click();
  await expect(page.getByTestId("live-analysis-page")).toBeVisible();
  await page.getByRole("link", { name: /返回任务选择/ }).click();
  const restored = new URL(page.url());
  expect(restored.searchParams.get("page")).toBe("2");
  expect(restored.searchParams.get("pageSize")).toBe("1");
  expect(restored.searchParams.get("subject")).toBe("科学");
  await details.click();
  await findMatrix(page);
  await page.reload();
  await expect(page.getByTestId("live-analysis-matrix")).toBeVisible();
  await page.getByRole("link", { name: /返回任务选择/ }).click();
  const defaults = new URL(page.url());
  expect(defaults.searchParams.get("page") ?? "1").toBe("1");
  expect(defaults.searchParams.get("pageSize") ?? "20").toBe("20");
  expect(defaults.searchParams.has("subject")).toBe(false);
});

test("只读核查进入阅卷，取消与保存草稿回跳保持原位置而不确认成绩", async ({ page }) => {
  await login(page);
  const row = fixture.students.find((student: any) => student.answerIds.includes(fixture.draftAnswerId));
  await page.goto(listPath({ classId: row.classId, keyword: "真实教师阅卷验证" }));
  await page.getByTestId("live-learning-task-list").getByRole("link", { name: "查看分析", exact: true }).click();
  const matrix = await findMatrix(page);
  expect(new URL(page.url()).searchParams.get("classId")).toBe(row.classId);
  let formalWrites = 0;
  page.on("request", request => { if (request.method() === "PUT" && /\/grade(?:\?|$)/.test(request.url())) formalWrites++; });
  await matrix.getByRole("button", { name: `${row.name} 第5题 待阅`, exact: true }).click();
  const inspector = page.getByTestId("live-analysis-inspector");
  await expect(inspector).toBeVisible();
  await inspector.getByRole("link", { name: "进入阅卷", exact: true }).click();
  await expect(page.getByTestId("live-grading-answer")).toContainText(row.name);
  await expect(page.getByRole("navigation", { name: "真实服务导航", exact: true }).getByRole("link", { name: "试卷任务", exact: true })).toHaveAttribute("aria-current", "page");
  await page.getByRole("button", { name: "返回原分析位置", exact: true }).click();
  const decision = page.getByRole("dialog", { name: "本题还有评分草稿", exact: true });
  await expect(decision).toBeVisible();
  await decision.getByRole("button", { name: "取消", exact: true }).click();
  await expect(page).toHaveURL(/\/grading\?/);
  await page.getByRole("button", { name: "返回原分析位置", exact: true }).click();
  await decision.getByRole("button", { name: "保存草稿后切换", exact: true }).click();
  await expect(inspector).toBeVisible();
  await activeLearning(page);
  expect(new URL(page.url()).searchParams.get("answerId")).toBe(fixture.draftAnswerId);
  expect(new URL(page.url()).searchParams.get("classId")).toBe(row.classId);
  expect(new URL(page.url()).searchParams.get("matrixDisplay")).toBe("table");
  expect(new URL(page.url()).searchParams.has("view")).toBe(false);
  expect(formalWrites).toBe(0);
});

test("筛选空结果和读取失败可恢复，换教师及学生清除入口私有数据", async ({ page, context }) => {
  await login(page);
  await page.goto(listPath({ keyword: "不存在的任务名称-学习入口" }));
  const list = page.getByTestId("live-learning-task-list");
  await expect(list).toContainText("没有符合条件的发布任务");
  await expect(list.getByRole("link", { name: "查看分析", exact: true })).toHaveCount(0);
  await page.goto(listPath());
  await expect(list.getByRole("link", { name: "查看分析", exact: true })).toHaveCount(2);
  await page.route("**/api/v1/teacher/tasks?*", route => route.fulfill({ status: 503, json: { error: { code: "DEPENDENCY_UNAVAILABLE", message: "隔离测试读取失败" } } }));
  await list.getByRole("button", { name: "刷新任务列表", exact: true }).click();
  await expect(list).toContainText("服务暂时不可用");
  await expect(list.getByRole("link", { name: "查看分析", exact: true })).toHaveCount(2);
  await page.unroute("**/api/v1/teacher/tasks?*");
  await list.getByRole("button", { name: /重试/, exact: false }).click();
  await expect(list.getByRole("link", { name: "查看分析", exact: true })).toHaveCount(2);
  const second = await context.newPage();
  await second.goto("/live/account");
  await second.getByRole("button", { name: "退出登录", exact: true }).click();
  await expect(second).toHaveURL(/\/live\/login/);
  await expect(page).toHaveURL(/\/live\/login/);
  await login(second, otherTeacher);
  await expect(page.getByTestId("live-identity")).toContainText("验证教师乙");
  await expect(list.getByRole("link", { name: "查看分析", exact: true })).toHaveCount(0);
  await second.getByRole("button", { name: "退出登录", exact: true }).click();
  await expect(second).toHaveURL(/\/live\/login/);
  await expect(page).toHaveURL(/\/live\/login/);
  await login(second, student);
  await expect(page).toHaveURL(/\/live\/student\/tasks$/);
  await expect(page.getByTestId("live-learning-task-list")).toHaveCount(0);
  await expect(page.getByTestId("live-sidebar")).toHaveCount(0);
  await page.goto("/live/teacher/learning/grades");
  await expect(page).toHaveURL(/\/live\/student\/tasks$/);
});

test("三个桌面尺寸及两种侧栏下入口、分析与占位没有整页横向溢出", async ({ page }) => {
  await login(page);
  for (const [width, height] of [[1280, 720], [1440, 900], [1920, 1080]]) {
    await page.setViewportSize({ width: width!, height: height! });
    for (const path of [listPath(), analysisPath({ view: "matrix", pageSize: "100" }), "/live/teacher/learning/students"]) {
      await page.goto(path);
      const sections = page.getByRole("navigation", { name: "学情分析分区", exact: true });
      if (path.includes("/analysis?")) {
        await expect(sections).toHaveCount(0);
        await expect(page.getByTestId("live-analysis-heading")).toBeVisible();
      } else await expect(sections.getByRole("link")).toHaveCount(4);
      for (const folded of [false, true]) {
        await compact(page, folded);
        await activeLearning(page);
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      }
    }
  }
});

test("明确退出通知后直接核验为同一教师，旧列表重建且可以继续查询", async ({ page, context }) => {
  await login(page);
  await page.goto(listPath());
  const list = page.getByTestId("live-learning-task-list");
  await expect(list.getByRole("link", { name: "查看分析", exact: true })).toHaveCount(2);
  const input = page.getByRole("textbox", { name: "任务关键词", exact: true });
  await input.fill("尚未查询的原标签页输入");
  await input.evaluate(element => element.setAttribute("data-before-logout", "old"));
  const other = await context.newPage();
  await other.goto("/live/account");
  const checked = page.waitForResponse(response => new URL(response.url()).pathname === "/api/v1/me" && response.status() === 200);
  await other.evaluate(() => { const channel = new BroadcastChannel("qingjuan-live-session"); channel.postMessage({ type: "session-changed", reason: "logout" }); channel.close(); });
  await checked;
  await expect(list.getByRole("link", { name: "查看分析", exact: true })).toHaveCount(2);
  await expect(input).toHaveValue("");
  await expect(input).not.toHaveAttribute("data-before-logout", "old");
  await input.fill("真实教师阅卷验证");
  await page.getByRole("button", { name: "查询任务", exact: true }).click();
  await expect(list.getByRole("link", { name: "查看分析", exact: true })).toHaveCount(1);
  expect(new URL(page.url()).searchParams.get("keyword")).toBe("真实教师阅卷验证");
  await activeLearning(page);
});
