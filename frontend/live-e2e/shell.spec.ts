import { pointFor, inputContent } from "./knowledge-support";
import { randomBytes } from "node:crypto";
import { test, expect, type Locator, type Page, type Route } from "@playwright/test";
import { requestSessionCheck } from "./session-sync";

const baseURL = process.env.QINGJUAN_E2E_BASE_URL || "http://127.0.0.1:5180";
const teacher = { login: process.env.QINGJUAN_E2E_TEACHER_A_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_A_PASSWORD };
const student = { login: process.env.QINGJUAN_E2E_STUDENT_LOGIN, password: process.env.QINGJUAN_E2E_STUDENT_PASSWORD };
test.skip(process.env.QINGJUAN_E2E_DISPOSABLE !== "1" || ![teacher, student].every((account) => account.login && account.password), "外壳验收只使用临时数据库与环境凭据");
test.setTimeout(90_000);
const suffix = randomBytes(4).toString("hex");
const dimensions = [[1280, 720], [1440, 900], [1920, 1080]] as const;

async function login(page: Page, credentials = teacher) {
  await page.goto("/live/login");
  await expect(page.getByRole("heading", { name: "登录青卷", exact: true })).toBeVisible();
  await expect(page.getByTestId("live-sidebar")).toHaveCount(0);
  await expect(page.getByRole("link", { name: "返回本地演示", exact: true })).toHaveCount(0);
  await page.getByLabel("账号", { exact: true }).fill(credentials.login!);
  await page.getByLabel("密码", { exact: true }).fill(credentials.password!);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page.getByTestId("live-identity")).toBeVisible();
  await expect(page.getByRole("link", { name: "返回本地演示", exact: true })).toHaveCount(0);
}

async function requestHeaders(page: Page) {
  const response = await page.request.get("/api/v1/me");
  expect(response.status()).toBe(200);
  return { "X-CSRF-Token": (await response.json()).csrfToken, Origin: baseURL, Referer: `${baseURL}/live/teacher/questions` };
}

async function seededEditors(page: Page) {
  const subject = `外壳-${suffix}`, point = await pointFor(page, subject);
  const questionResponse = await page.request.post("/api/v1/teacher/questions", {
    headers: await requestHeaders(page),
    data: { defaultScore: 5, content: { questionType: "essay", subject, stem: [{ type: "text", text: `原始题面-${suffix}` }], options: [], blankCount: 0, referenceAnswer: "以实验记录为依据说明。", rubric: "说明依据与推理。", knowledgePointIds: [point.id] } },
  });
  expect(questionResponse.status()).toBe(201);
  const question = await questionResponse.json();
  const paperResponse = await page.request.post("/api/v1/teacher/papers", {
    headers: await requestHeaders(page),
    data: { title: `工作区试卷-${suffix}`, subject, description: "布局验收使用的临时试卷", items: [{ paperItemId: null, clientItemKey: "shell-source", sourceQuestionId: question.id, order: 1, score: 0.29, content: inputContent(question.content) }] },
  });
  expect(paperResponse.status()).toBe(201);
  return { question, paper: (await paperResponse.json()).paper };
}

async function setCollapsed(page: Page, collapsed: boolean) {
  const sidebar = page.getByTestId("live-sidebar");
  const toggle = page.getByTestId("live-sidebar-toggle");
  const expanded = await toggle.getAttribute("aria-expanded");
  if (expanded !== String(!collapsed)) await toggle.click();
  await expect(toggle).toHaveAttribute("aria-expanded", String(!collapsed));
  await expect(sidebar).toHaveAttribute("data-collapsed", String(collapsed));
  await expect.poll(async () => Math.round((await sidebar.boundingBox())?.width ?? 0)).toBe(collapsed ? 72 : 224);
}

async function checkWorkspace(page: Page, saveBar?: Locator) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  const sidebar = await page.getByTestId("live-sidebar").boundingBox();
  expect(sidebar).not.toBeNull();
  const heading = await page.locator("main h1").first().boundingBox();
  expect(heading).not.toBeNull();
  expect(heading!.x).toBeGreaterThanOrEqual(sidebar!.x + sidebar!.width);
  if (saveBar) {
    const bar = await saveBar.boundingBox();
    expect(bar).not.toBeNull();
    expect(bar!.x).toBeGreaterThanOrEqual(sidebar!.x + sidebar!.width);
    expect(bar!.x + bar!.width).toBeLessThanOrEqual(page.viewportSize()!.width + 1);
    expect(bar!.y).toBeGreaterThanOrEqual(0);
    expect(bar!.y + bar!.height).toBeLessThanOrEqual(page.viewportSize()!.height + 1);
  }
}

async function checkAndWait(page: Page) {
  const identity = page.waitForResponse((response) => new URL(response.url()).pathname === "/api/v1/me");
  await requestSessionCheck(page);
  await identity;
}

async function decision(page: Page, name: "取消切换" | "放弃修改" | "保存后切换") {
  const dialog = page.getByRole("dialog", { name: "还有未保存的修改", exact: true });
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name, exact: true }).click();
  await expect(dialog).toBeHidden();
}

test("教师恢复原侧栏、位置与真实身份，三个桌面尺寸的普通管理页可折叠", async ({ page }) => {
  await login(page);
  const identity = await page.request.get("/api/v1/me");
  const user = (await identity.json()).user;
  await expect(page.getByTestId("live-teacher-shell")).toBeVisible();
  await expect(page.getByTestId("live-sidebar")).toHaveCSS("background-color", "rgb(23, 50, 57)");
  await expect(page.getByTestId("live-identity")).toContainText(user.name);
  await expect(page.getByTestId("live-identity")).not.toContainText("陈老师");
  const nav = page.getByRole("navigation", { name: "真实服务导航", exact: true });
  await expect(nav.getByRole("link", { name: "工作台", exact: true })).toHaveAttribute("href", "/live/teacher/workbench");
  await expect(nav.locator('[aria-disabled="true"]')).toHaveCount(0);
  await expect(nav.getByRole("link", { name: "学情分析", exact: true })).toHaveAttribute("href", "/live/teacher/learning/tasks");
  for (const [path, title, menu] of [
    ["/live/teacher/classes", "我的班级", "我的班级"],
    ["/live/teacher/questions", "我的题库", "我的题库"],
    ["/live/teacher/papers", "我的试卷", "我的试卷"],
  ]) {
    await nav.getByRole("link", { name: menu!, exact: true }).click();
    await expect(page).toHaveURL((url) => url.pathname === path);
    await expect(page.getByRole("navigation", { name: "当前位置", exact: true })).toContainText(title!);
    await expect(nav.getByRole("link", { name: menu!, exact: true })).toHaveAttribute("aria-current", "page");
  }
  await nav.getByRole("link", { name: "我的班级", exact: true }).click();
  await expect(page.getByRole("heading", { name: "我的班级", exact: true })).toBeVisible();
  for (const [width, height] of dimensions) {
    await page.setViewportSize({ width, height });
    for (const collapsed of [false, true]) {
      await setCollapsed(page, collapsed);
      await checkWorkspace(page);
      await expect(nav.getByRole("link", { name: "我的班级", exact: true })).toHaveAttribute("aria-current", "page");
      await page.screenshot({ path: `test-results/live-shell-classes-${width}-${collapsed ? "compact" : "expanded"}.png`, fullPage: true, animations: "disabled" });
    }
  }
  await page.getByRole("link", { name: "账户", exact: true }).click();
  await expect(page.getByRole("heading", { name: "我的账户", exact: true })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "当前位置", exact: true })).toContainText("我的账户");
  await expect(page.getByTestId("live-sidebar")).toBeVisible();
});

test("题库与非空试卷编辑三尺寸展开折叠，保存栏属于工作区且输入不重建", async ({ page }) => {
  await login(page);
  const { question, paper } = await seededEditors(page);
  const location = page.getByRole("navigation", { name: "当前位置", exact: true });
  const navigation = page.getByRole("navigation", { name: "真实服务导航", exact: true });
  async function checkBreakpoints(kind: string, bar: Locator, checkDraft: () => Promise<void>) {
    for (const [width, height] of dimensions) {
      await page.setViewportSize({ width, height });
      for (const collapsed of [false, true]) {
        await setCollapsed(page, collapsed);
        await checkDraft();
        await checkWorkspace(page, bar);
        await page.screenshot({ path: `test-results/live-shell-${kind}-${width}-${collapsed ? "compact" : "expanded"}.png`, fullPage: true, animations: "disabled" });
      }
    }
  }

  await page.goto(`/live/teacher/questions/${question.id}/edit`);
  const field = page.getByRole("textbox", { name: "题干文字 1", exact: true });
  const questionDraft = `题目未保存-${suffix}`;
  await expect(field).toHaveValue(question.content.stem[0].text);
  await field.fill(questionDraft);
  await field.evaluate((element) => element.setAttribute("data-shell-instance", "kept"));
  await expect(location).toContainText("编辑题目");
  await expect(navigation.getByRole("link", { name: "我的题库", exact: true })).toHaveAttribute("aria-current", "page");
  await checkBreakpoints("question", page.locator(".question-save-bar"), async () => {
    await expect(field).toHaveValue(questionDraft);
    await expect(field).toHaveAttribute("data-shell-instance", "kept");
  });
  await field.fill(question.content.stem[0].text);

  await page.goto(`/live/teacher/papers/${paper.id}/edit`);
  const paperBar = page.locator(".paper-bar");
  const title = paperBar.getByRole("heading", { name: paper.title, exact: true });
  const editInfo = paperBar.getByRole("button", { name: "修改试卷信息", exact: true });
  const info = page.getByRole("dialog", { name: "修改试卷信息", exact: true });
  const description = info.getByRole("textbox", { name: "试卷说明", exact: true });
  const apply = info.getByRole("button", { name: "应用修改", exact: true });
  const paperDraft = `试卷未保存-${suffix}`;
  await expect(title).toBeVisible();
  await expect(location).toContainText("编排试卷");
  await expect(navigation.getByRole("link", { name: "我的试卷", exact: true })).toHaveAttribute("aria-current", "page");
  await editInfo.click();
  await expect(description).toHaveValue(paper.description);
  await description.fill(paperDraft);
  await apply.click();
  await expect(info).toBeHidden();
  await page.getByTestId("paper-picker").evaluate((element) => element.setAttribute("data-shell-instance", "kept"));
  await checkBreakpoints("paper", paperBar, async () => {
    await expect(page.getByTestId("paper-picker")).toHaveAttribute("data-shell-instance", "kept");
    await expect(paperBar.getByRole("status")).toHaveText("整卷有未保存修改");
    await editInfo.click();
    await expect(description).toHaveValue(paperDraft);
    await info.getByRole("button", { name: "取消", exact: true }).click();
    await expect(info).toBeHidden();
  });
  await editInfo.click();
  await description.fill(paper.description);
  await apply.click();
  await expect(info).toBeHidden();
});

test("保存整卷期间顶部工具栏与退出按钮保持尺寸", async ({ page }) => {
  await login(page);
  const { paper } = await seededEditors(page);
  await page.goto(`/live/teacher/papers/${paper.id}/edit`);
  const editInfo = page.getByRole("button", { name: "修改试卷信息", exact: true });
  await editInfo.click();
  const info = page.getByRole("dialog", { name: "修改试卷信息", exact: true });
  const description = `保存期间顶部工具栏-${suffix}`;
  await info.getByRole("textbox", { name: "试卷说明", exact: true }).fill(description);
  await info.getByRole("button", { name: "应用修改", exact: true }).click();
  await expect(info).toBeHidden();

  const toolbar = page.locator(".live-topbar");
  const logout = toolbar.getByRole("button", { name: "退出登录", exact: true });
  const save = page.getByRole("button", { name: "保存整卷", exact: true });
  const regions = [
    { name: "顶部工具栏", locator: toolbar },
    { name: "当前位置", locator: toolbar.getByRole("navigation", { name: "当前位置", exact: true }) },
    { name: "身份与操作区", locator: toolbar.locator(".live-topbar-actions") },
    { name: "退出按钮", locator: logout },
  ];
  async function layout() {
    return Promise.all(regions.map(async ({ name, locator }) => {
      const box = await locator.boundingBox();
      expect(box, name).not.toBeNull();
      return box!;
    }));
  }
  await expect(logout).toBeEnabled();
  const before = await layout();
  async function expectSteady(phase: string) {
    const current = await layout();
    for (const [index, region] of regions.entries()) {
      for (const key of ["x", "y", "width", "height"] as const) {
        expect(Math.abs(current[index]![key] - before[index]![key]), `${phase}${region.name} ${key}`).toBeLessThanOrEqual(1);
      }
    }
  }

  const detail = (url: URL) => url.pathname === `/api/v1/teacher/papers/${paper.id}`;
  let release!: () => void;
  const hold = new Promise<void>((resolve) => { release = resolve; });
  const delayWrite = async (route: Route) => {
    if (route.request().method() === "PUT") await hold;
    return route.continue();
  };
  await page.route(detail, delayWrite);
  try {
    const writing = page.waitForRequest((request) => request.method() === "PUT" && detail(new URL(request.url())));
    await save.click();
    await writing;
    await expect(logout).toBeDisabled();
    await expect(logout).not.toHaveClass(/\bis-loading\b/);
    await expectSteady("提交期间");
    const written = page.waitForResponse((response) => response.request().method() === "PUT" && detail(new URL(response.url())));
    release();
    expect((await written).status()).toBe(200);
    await expect(page.getByText("整卷已保存并重新读取。", { exact: true })).toBeVisible();
    await expect(logout).toBeEnabled();
    await expectSteady("保存后");
    await editInfo.click();
    await expect(info.getByRole("textbox", { name: "试卷说明", exact: true })).toHaveValue(description);
  } finally {
    release();
    await page.unroute(detail, delayWrite);
  }
});

test("切回保持新题输入、滚动位置和工作区，不发送登录核验", async ({ page, context }) => {
  await login(page);
  await page.goto("/live/teacher/questions/new");
  await page.getByRole("textbox", { name: "题干文字 1", exact: true }).fill("切出前尚未保存的题干");
  const field = page.getByRole("textbox", { name: "题目评分说明", exact: true });
  await field.fill("切出前尚未保存的评分说明");
  await field.scrollIntoViewIfNeeded();
  await field.evaluate((element) => element.setAttribute("data-shell-instance", "original"));
  const position = await page.evaluate(() => window.scrollY);
  expect(position).toBeGreaterThan(0);
  let reads = 0;
  page.on("request", request => { if (new URL(request.url()).pathname === "/api/v1/me") reads++; });
  const other = await context.newPage();
  try {
    await other.goto("about:blank");
    await page.bringToFront();
    await page.evaluate(() => {
      window.dispatchEvent(new Event("focus"));
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await expect(field).toHaveValue("切出前尚未保存的评分说明");
    await expect(field).toHaveAttribute("data-shell-instance", "original");
    await expect(page.locator(".verification-cover")).toHaveCount(0);
    expect(Math.abs(await page.evaluate(() => window.scrollY) - position)).toBeLessThanOrEqual(2);
    expect(reads).toBe(0);
  } finally { await other.close(); }
});

test("同用户核验保留编辑实例，连接失败遮罩工作区而不丢草稿", async ({ page }) => {
  await login(page);
  const { question } = await seededEditors(page);
  await page.goto(`/live/teacher/questions/${question.id}/edit`);
  const field = page.getByRole("textbox", { name: "题干文字 1", exact: true });
  await field.fill(`核验保留-${suffix}`);
  await field.evaluate((element) => element.setAttribute("data-shell-instance", "original"));
  await checkAndWait(page);
  await expect(field).toBeVisible();
  await expect(field).toHaveValue(`核验保留-${suffix}`);
  await expect(field).toHaveAttribute("data-shell-instance", "original");
  let fail = true;
  await page.route("**/api/v1/me", async (route) => {
    if (fail) { fail = false; await route.fulfill({ status: 503, json: { error: { code: "DEPENDENCY_UNAVAILABLE", message: "核验连接失败" } } }); }
    else await route.continue();
  });
  await checkAndWait(page);
  await expect(page.getByRole("button", { name: "重新确认登录状态", exact: true })).toBeVisible();
  await expect(field).toBeHidden();
  await page.getByRole("button", { name: "重新确认登录状态", exact: true }).click();
  await expect(field).toBeVisible();
  await expect(field).toHaveValue(`核验保留-${suffix}`);
  await expect(field).toHaveAttribute("data-shell-instance", "original");
  await page.getByTestId("live-sidebar-toggle").click();
  await expect(field).toHaveValue(`核验保留-${suffix}`);
});

test("外壳退出保留草稿三选，取消不离开、放弃不写入、保存后才退出", async ({ page }) => {
  await login(page);
  const { question } = await seededEditors(page);
  const path = `/live/teacher/questions/${question.id}/edit`;
  await page.goto(path);
  const field = page.getByRole("textbox", { name: "题干文字 1", exact: true });
  await field.fill(`退出草稿-${suffix}`);
  await page.getByRole("button", { name: "退出登录", exact: true }).click();
  await decision(page, "取消切换");
  await expect(page).toHaveURL((url) => url.pathname === path);
  await expect(field).toHaveValue(`退出草稿-${suffix}`);
  await expect(page.getByTestId("live-sidebar")).toBeVisible();
  await page.getByRole("button", { name: "退出登录", exact: true }).click();
  await decision(page, "放弃修改");
  await expect(page).toHaveURL(/\/live\/login/);
  await expect(page.getByTestId("live-sidebar")).toHaveCount(0);
  await login(page);
  await page.goto(path);
  await expect(field).toHaveValue(question.content.stem[0].text);
  await field.fill(`保存后退出-${suffix}`);
  await page.getByRole("button", { name: "退出登录", exact: true }).click();
  await decision(page, "保存后切换");
  await expect(page).toHaveURL(/\/live\/login/);
  await expect(page.getByTestId("live-sidebar")).toHaveCount(0);
  await login(page);
  await page.goto(path);
  await expect(field).toHaveValue(`保存后退出-${suffix}`);
});

test("共享Cookie换为学生后清理教师外壳和草稿，学生空间无侧栏", async ({ page, context }) => {
  await login(page);
  await page.goto("/live/teacher/questions/new");
  await page.getByRole("textbox", { name: "题干文字 1", exact: true }).fill(`旧教师输入-${suffix}`);
  const other = await context.newPage();
  await other.goto("/live/account");
  await other.getByRole("button", { name: "退出登录", exact: true }).click();
  await expect(other).toHaveURL(/\/live\/login/);
  await login(other, student);
  await page.bringToFront();
  await expect(page).toHaveURL((url) => url.pathname === "/live/student/tasks");
  await expect(page.getByTestId("live-identity")).toContainText("学生");
  await expect(page.getByTestId("live-sidebar")).toHaveCount(0);
  await expect(page.getByTestId("live-teacher-shell")).toHaveCount(0);
  await expect(page.getByRole("textbox", { name: "题干文字 1", exact: true })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "我的班级", exact: true })).toHaveCount(0);
  await page.goto("/live/teacher/papers");
  await expect(page).toHaveURL((url) => url.pathname === "/live/student/tasks");
  await expect(page.getByTestId("live-sidebar")).toHaveCount(0);
  await page.screenshot({ path: "test-results/live-shell-student-account.png", fullPage: true, animations: "disabled" });
});
