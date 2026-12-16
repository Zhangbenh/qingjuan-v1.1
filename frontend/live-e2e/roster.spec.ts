import { requestSessionCheck } from "./session-sync";
import { chooseSubject } from "./subject-select";
import { randomBytes } from "node:crypto";
import { test, expect, type Page } from "@playwright/test";
const baseURL = process.env.QINGJUAN_E2E_BASE_URL || "http://127.0.0.1:5180";
const teacher = { login: process.env.QINGJUAN_E2E_TEACHER_A_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_A_PASSWORD };
const teacherB = { login: process.env.QINGJUAN_E2E_TEACHER_B_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_B_PASSWORD };
const initialPassword = process.env.QINGJUAN_E2E_STUDENT_PASSWORD;
test.skip(process.env.QINGJUAN_E2E_DISPOSABLE !== "1" || !teacher.login || !teacher.password || !teacherB.login || !teacherB.password || !initialPassword, "名单E2E仅使用环境注入的临时库账号");
test.setTimeout(90_000);
const suffix = randomBytes(4).toString("hex");
async function login(page: Page, credentials = teacher) {
  await page.goto("/live/login");
  await page.getByLabel("账号", { exact: true }).fill(credentials.login!);
  await page.getByLabel("密码", { exact: true }).fill(credentials.password!);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page.getByTestId("live-identity")).toBeVisible();
}
async function createClass(page: Page, name: string, year: string, number: number) {
  await page.goto("/live/teacher/classes");
  await page.getByRole("button", { name: "新建班级", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "新建班级", exact: true });
  await dialog.getByLabel("班级名称", { exact: true }).fill(name);
  await dialog.getByLabel("新班级学年").fill(year);
  await dialog.getByLabel("新班级年级").fill("5");
  await dialog.getByLabel("新班级班号").fill(String(number));
  await dialog.getByRole("button", { name: "创建班级", exact: true }).click();
  await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
  return new URL(page.url()).pathname.split("/").at(-1)!;
}
async function createStudent(page: Page, name: string, account: string) {
  await page.getByRole("button", { name: "新增学生", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "新增学生", exact: true });
  await dialog.getByLabel("学生姓名").fill(name);
  await dialog.getByLabel("学生登录名").fill(account);
  await dialog.getByLabel("学生学号").fill(`00${account}`);
  await dialog.getByLabel("学生初始密码").fill(initialPassword!);
  await dialog.getByLabel("确认学生密码").fill(initialPassword!);
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(dialog).not.toBeVisible();
  await expect(page.getByRole("dialog", { name: "学生资料", exact: true })).toBeVisible();
  await expect.poll(() => new URL(page.url()).searchParams.get("studentId")).not.toBeNull();
  return new URL(page.url()).searchParams.get("studentId")!;
}
async function confirm(page: Page) { await page.getByRole("button", { name: "确认", exact: true }).click(); }
async function confirmRevokedSession(page: Page, code: "ACCOUNT_DISABLED" | "SESSION_REVOKED") {
  const read = page.waitForResponse((response) => response.request().method() === "GET" && new URL(response.url()).pathname === "/api/v1/student/tasks");
  if (new URL(page.url()).pathname === "/live/student/tasks") {
    await page.getByRole("button", { name: "刷新", exact: true }).click();
  } else {
    await page.getByRole("link", { name: "我的试卷", exact: true }).click();
  }
  const result = await read;
  expect(result.status()).toBe(code === "ACCOUNT_DISABLED" ? 403 : 401);
  expect((await result.json()).error.code).toBe(code);
  await expect(page).toHaveURL(/\/live\/login/);
}
async function chooseTarget(page: Page, name: string, continuation = false) {
  await page.getByRole("button", { name: "调整班级", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "调整学生班级", exact: true });
  if (continuation) { const radio = dialog.getByRole("radio", { name: "跨学年续班" }); await radio.press("Space"); await expect(radio).toBeChecked(); }
  await dialog.getByRole("combobox", { name: "目标班级", exact: true }).press("Enter");
  await page.getByRole("option", { name: new RegExp(name) }).click();
  if (continuation) {
    const year = await dialog.getByLabel("目标学年", { exact: true }).inputValue();
    let joins = 0;
    const count = (request: import("@playwright/test").Request) => { if (request.method() === "POST" && new URL(request.url()).pathname.endsWith("/students/join")) joins++; };
    page.on("request", count);
    const start = Number(year.slice(0, 4)) + 1;
    await dialog.getByLabel("目标学年", { exact: true }).fill(`${start}-${start + 1}`);
    await dialog.getByRole("button", { name: "保存", exact: true }).click();
    await expect(dialog.getByText("请查询并选择符合目标学年的班级。", { exact: true })).toBeVisible();
    expect(joins).toBe(0);
    page.off("request", count);
    await dialog.getByLabel("目标学年", { exact: true }).fill(year);
    await dialog.getByRole("button", { name: "查询目标班级", exact: true }).click();
    await dialog.getByRole("combobox", { name: "目标班级", exact: true }).press("Enter");
    await page.getByRole("option", { name: new RegExp(name) }).click();
  }
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(dialog).not.toBeVisible();
  await expect(page.getByRole("dialog", { name: "学生资料", exact: true })).not.toBeVisible();
}
async function checkStudentLayouts(page: Page) {
  const drawer = page.getByRole("dialog", { name: "学生资料", exact: true });
  for (const [width, height] of [[1280, 720], [1440, 900], [1920, 1080]]) {
    await page.setViewportSize({ width: width!, height: height! });
    await expect(drawer.getByRole("button", { name: "编辑资料", exact: true })).toBeEnabled();
    await expect(drawer.locator(".el-loading-mask")).toBeHidden();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    const button = await drawer.getByRole("button", { name: "编辑资料", exact: true }).boundingBox();
    expect(button && button.y >= 0 && button.y + button.height <= height!).toBeTruthy();
    await page.screenshot({ path: `test-results/live-roster-drawer-${width}.png`, fullPage: true, animations: "disabled" });
  }
  await drawer.getByRole("button", { name: "关闭此对话框", exact: true }).click();
  await expect(drawer).not.toBeVisible();
  for (const [width, height] of [[1280, 720], [1440, 900], [1920, 1080]]) {
    await page.setViewportSize({ width: width!, height: height! });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({ path: `test-results/live-roster-students-${width}.png`, fullPage: true, animations: "disabled" });
  }
  await page.getByRole("button", { name: "查看学生", exact: true }).click();
  await drawer.getByRole("button", { name: "编辑资料", exact: true }).click();
  const edit = page.getByRole("dialog", { name: "编辑学生资料", exact: true });
  for (const [width, height] of [[1280, 720], [1440, 900], [1920, 1080]]) {
    await page.setViewportSize({ width: width!, height: height! });
    const button = await edit.getByRole("button", { name: "保存", exact: true }).boundingBox();
    expect(button && button.y >= 0 && button.y + button.height <= height!).toBeTruthy();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({ path: `test-results/live-roster-editor-${width}.png`, fullPage: true, animations: "disabled" });
  }
  await edit.getByRole("button", { name: "取消", exact: true }).click();
  await expect(edit).not.toBeVisible();
  await page.setViewportSize({ width: 1440, height: 900 });
}
test("名单完整链：新建编辑、停用启用、重置、转班续班、离班与空班归档", async ({ page, browser }) => {
  const studentContext = await browser.newContext({ baseURL });
  try {
  await login(page);
  const targetName = `同年目标-${suffix}`, futureName = `跨年目标-${suffix}`, sourceName = `名单来源-${suffix}`;
  const targetId = await createClass(page, targetName, "2031-2032", 2);
  const futureId = await createClass(page, futureName, "2032-2033", 1);
  const sourceId = await createClass(page, sourceName, "2031-2032", 1);
  await page.getByRole("button", { name: "修改班名", exact: true }).click();
  await page.getByRole("textbox", { name: "修改班级名称", exact: true }).fill(`${sourceName}-改名`);
  await page.getByRole("dialog", { name: "修改班级名称", exact: true }).getByRole("button", { name: "保存", exact: true }).click();
  await expect(page.getByRole("heading", { name: `${sourceName}-改名`, exact: true })).toBeVisible();
  const studentId = await createStudent(page, `名单学生-${suffix}`, `roster-${suffix}`);
  await checkStudentLayouts(page);
  const studentPage = await studentContext.newPage();
  await login(studentPage, { login: `roster-${suffix}`, password: initialPassword });
  await expect(studentPage).toHaveURL(/\/live\/student\/tasks$/);
  await studentPage.goto("/live/account");
  await expect(studentPage.getByText(`2031-2032 · ${sourceName}-改名`, { exact: true })).toBeVisible();
  await page.bringToFront();
  await expect(page.getByRole("button", { name: "归档班级", exact: true })).toBeDisabled();
  await page.getByRole("button", { name: "编辑资料", exact: true }).click();
  await page.getByLabel("学生姓名").fill(`更新学生-${suffix}`);
  await page.getByRole("dialog", { name: "编辑学生资料", exact: true }).getByRole("button", { name: "保存", exact: true }).click();
  await page.getByRole("button", { name: "停用账号", exact: true }).click(); await confirm(page);
  await expect(page.getByRole("button", { name: "启用账号", exact: true })).toBeVisible();
  await confirmRevokedSession(studentPage, "ACCOUNT_DISABLED");
  await page.bringToFront();
  await page.getByRole("button", { name: "启用账号", exact: true }).click(); await confirm(page);
  await expect(page.getByRole("button", { name: "停用账号", exact: true })).toBeVisible();
  await login(studentPage, { login: `roster-${suffix}`, password: initialPassword });
  await page.bringToFront();
  await page.getByRole("button", { name: "重置密码", exact: true }).click();
  const password = `test-${randomBytes(20).toString("hex")}`;
  await page.getByLabel("学生新密码").fill(password); await page.getByLabel("确认学生密码").fill(password);
  await page.getByRole("dialog", { name: "重置学生密码", exact: true }).getByRole("button", { name: "保存", exact: true }).click();
  await expect(page.getByRole("dialog", { name: "重置学生密码", exact: true })).not.toBeVisible();
  // No focus refresh before this edit: A35's own A29 refresh must supply the new baseline.
  await page.getByRole("button", { name: "编辑资料", exact: true }).click();
  await page.getByLabel("学生姓名").fill(`重置后编辑-${suffix}`);
  await page.getByRole("dialog", { name: "编辑学生资料", exact: true }).getByRole("button", { name: "保存", exact: true }).click();
  await expect(page.getByRole("dialog", { name: "编辑学生资料", exact: true })).not.toBeVisible();
  await expect(page.getByRole("cell", { name: `重置后编辑-${suffix}`, exact: true })).toBeVisible();
  await confirmRevokedSession(studentPage, "SESSION_REVOKED");
  await login(studentPage, { login: `roster-${suffix}`, password });
  await expect(studentPage).toHaveURL(/\/live\/student\/tasks$/);
  await page.bringToFront();
  await chooseTarget(page, targetName);
  await page.goto(`/live/teacher/classes/${targetId}?studentId=${studentId}`);
  await expect(page.getByRole("button", { name: "调整班级", exact: true })).toBeVisible();
  await chooseTarget(page, futureName, true);
  await page.goto(`/live/teacher/classes/${futureId}?studentId=${studentId}`);
  await expect(page.getByRole("button", { name: "办理离班", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "办理离班", exact: true }).click(); await confirm(page);
  await expect(page.getByRole("dialog", { name: "学生资料", exact: true })).not.toBeVisible();
  await page.getByRole("button", { name: "归档班级", exact: true }).click(); await confirm(page);
  await expect(page.getByRole("button", { name: "新增学生", exact: true })).toHaveCount(0);
  await expect(page.getByText("班级已归档。", { exact: true })).toBeVisible();
  await page.goto(`/live/teacher/classes/${sourceId}`);
  await expect(page.getByText(/在籍 0 人/)).toBeVisible();
  await page.screenshot({ path: "test-results/live-roster-empty-source.png", fullPage: true, animations: "disabled" });
  } finally { await studentContext.close(); }
});

test("任教配置与普通任课教师最小只读资料", async ({ page, browser }) => {
  await login(page);
  const name = `任教班级-${suffix}`, id = await createClass(page, name, "2034-2035", 1);
  const studentId = await createStudent(page, `只读学生-${suffix}`, `readonly-${suffix}`);
  await page.goto(`/live/teacher/classes/${id}?tab=teachers`);
  await page.getByRole("button", { name: "编辑任教配置", exact: true }).click();
  const teacherSelect = page.locator(".teacher-candidate-select");
  await teacherSelect.click();
  await expect(page.getByRole("option", { name: "验证教师乙", exact: true })).toBeVisible();
  await teacherSelect.getByRole("combobox", { name: "选择任教教师", exact: true }).fill("没有这个教师");
  await expect(page.getByText("没有找到", { exact: true })).toBeVisible();
  await teacherSelect.getByRole("combobox", { name: "选择任教教师", exact: true }).fill(teacherB.login!);
  await expect(page.getByRole("option", { name: "验证教师乙", exact: true })).toBeVisible();
  await page.getByRole("option", { name: "验证教师乙", exact: true }).click();
  await chooseSubject(page.locator(".teacher-editor .subject-field"), "科学"); await page.getByRole("button", { name: "添加任教", exact: true }).click();
  await teacherSelect.click();
  await expect(page.getByRole("option", { name: "验证教师乙（已在列表）", exact: true })).toBeDisabled();
  await page.keyboard.press("Escape");
  await page.getByRole("tab", { name: "学生名单", exact: true }).click();
  await expect(page.getByRole("dialog", { name: "还有未保存的修改" })).toBeVisible();
  await page.getByRole("button", { name: "取消切换", exact: true }).click();
  await expect(page.getByRole("button", { name: "保存任教配置", exact: true })).toBeVisible();
  await page.getByRole("tab", { name: "学生名单", exact: true }).click();
  await page.getByRole("button", { name: "保存后切换", exact: true }).click();
  await expect(page.getByRole("button", { name: "新增学生", exact: true })).toBeVisible();
  const context = await browser.newContext({ baseURL });
  try {
    const other = await context.newPage(); await login(other, teacherB);
    await other.goto(`/live/teacher/classes/${id}?studentId=${studentId}`);
    await expect(other.getByRole("heading", { name, exact: true })).toBeVisible();
    await expect(other.getByText("负责人：验证教师甲", { exact: false })).toBeVisible();
    await expect(other.getByRole("button", { name: "编辑资料", exact: true })).toHaveCount(0);
    await expect(other.getByRole("button", { name: "新增学生", exact: true })).toHaveCount(0);
    await expect(other.getByText(`readonly-${suffix}`, { exact: true })).toHaveCount(0);
    await other.screenshot({ path: "test-results/live-roster-readonly.png", fullPage: true, animations: "disabled" });
    await other.goto(`/live/teacher/classes/${id}?tab=teachers`);
    await expect(other.getByRole("cell", { name: "科学", exact: true })).toBeVisible();
    await expect(other.getByRole("button", { name: "编辑任教配置", exact: true })).toHaveCount(0);
  } finally { await context.close(); }
});

test("同用户会话核验保留草稿，旧基线冲突不覆盖并可放弃修改", async ({ page, context }) => {
  await login(page);
  const id = await createClass(page, `冲突班级-${suffix}`, "2036-2037", 1);
  const studentId = await createStudent(page, `冲突学生-${suffix}`, `conflict-${suffix}`);
  await page.getByRole("button", { name: "编辑资料", exact: true }).click();
  await page.getByLabel("学生姓名").fill("保留的本地修改");
  let failCheck = true;
  await page.route("**/api/v1/me", async (route) => {
    if (failCheck) { failCheck = false; await route.fulfill({ status: 503, json: { error: { code: "DEPENDENCY_UNAVAILABLE", message: "测试核验失败" }, traceId: "00000000-0000-4000-8000-000000000002" } }); }
    else await route.continue();
  });
  await requestSessionCheck(page);
  await expect(page.getByRole("button", { name: "重新确认登录状态", exact: true })).toBeVisible();
  await expect(page.getByRole("dialog", { name: "编辑学生资料", exact: true })).not.toBeVisible();
  await page.getByRole("button", { name: "重新确认登录状态", exact: true }).click();
  await expect(page.getByLabel("学生姓名")).toHaveValue("保留的本地修改");
  const other = await context.newPage(); await other.goto(`/live/teacher/classes/${id}?studentId=${studentId}`);
  await other.getByRole("button", { name: "编辑资料", exact: true }).click();
  await other.getByLabel("学生姓名").fill("另一窗口已保存");
  await other.getByRole("dialog", { name: "编辑学生资料", exact: true }).getByRole("button", { name: "保存", exact: true }).click();
  await expect(other.getByRole("dialog", { name: "编辑学生资料", exact: true })).not.toBeVisible();
  await page.bringToFront();
  await expect(page.getByLabel("学生姓名")).toHaveValue("保留的本地修改");
  const dialog = page.getByRole("dialog", { name: "编辑学生资料", exact: true });
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(dialog.getByText(/当前输入已保留/)).toBeVisible();
  await expect(page.getByLabel("学生姓名")).toHaveValue("保留的本地修改");
  await dialog.getByRole("button", { name: "取消", exact: true }).click();
  await page.getByRole("button", { name: "放弃修改", exact: true }).click();
  await expect(dialog).not.toBeVisible();
  await page.reload();
  await expect(page.getByRole("dialog", { name: "学生资料", exact: true }).getByText("另一窗口已保存", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "编辑资料", exact: true }).click();
  await page.getByLabel("学生姓名").fill("换身份后必须清除的输入");
  await other.goto("/live/account");
  await other.getByRole("button", { name: "退出登录", exact: true }).click();
  await page.bringToFront();
  await expect(page).toHaveURL(/\/live\/login/);
  await expect(page.getByLabel("学生姓名")).toHaveCount(0);
});

test("写入成功但名单读取失败，不把已完成的新建误报为失败或自动重建", async ({ page }) => {
  await login(page);
  const id = await createClass(page, `刷新失败班级-${suffix}`, "2038-2039", 1);
  let failRead = true, writes = 0;
  page.on("request", (request) => { if (request.method() === "POST" && new URL(request.url()).pathname === `/api/v1/teacher/classes/${id}/students`) writes++; });
  await page.route((url) => url.pathname === `/api/v1/teacher/classes/${id}/students` && url.search !== "", async (route) => {
    if (failRead) { failRead = false; await route.fulfill({ status: 503, json: { error: { code: "DEPENDENCY_UNAVAILABLE", message: "测试读取失败" }, traceId: "00000000-0000-4000-8000-000000000001" } }); }
    else await route.continue();
  });
  await createStudent(page, `保存成功学生-${suffix}`, `saved-${suffix}`);
  await expect(page.getByText("已保存，但页面刷新失败。请重试读取，不必重复保存。", { exact: true })).toBeVisible();
  await page.getByRole("dialog", { name: "学生资料", exact: true }).getByRole("button", { name: "关闭此对话框", exact: true }).click();
  await page.getByRole("button", { name: "重试读取", exact: true }).click();
  await expect(page.getByRole("cell", { name: `保存成功学生-${suffix}`, exact: true })).toBeVisible();
  await expect(page.getByText("已保存，页面已重新加载。", { exact: true })).toBeVisible();
  expect(writes).toBe(1);
});

async function fillNewClass(page: Page, name: string, number: number) {
  await page.goto("/live/teacher/classes");
  await page.getByRole("button", { name: "新建班级", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "新建班级", exact: true });
  await dialog.getByLabel("班级名称", { exact: true }).fill(name);
  await dialog.getByLabel("新班级学年").fill("2040-2041");
  await dialog.getByLabel("新班级年级").fill("5");
  await dialog.getByLabel("新班级班号").fill(String(number));
  return dialog;
}
async function fillNewStudent(page: Page, name: string, account: string) {
  await page.getByRole("button", { name: "新增学生", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "新增学生", exact: true });
  await dialog.getByLabel("学生姓名").fill(name);
  await dialog.getByLabel("学生登录名").fill(account);
  await dialog.getByLabel("学生学号").fill(`00${account}`);
  await dialog.getByLabel("学生初始密码").fill(initialPassword!);
  await dialog.getByLabel("确认学生密码").fill(initialPassword!);
  return dialog;
}
async function duplicateCreation(page: Page, path: string, body: unknown, code: string) {
  const me = await (await page.request.get("/api/v1/me")).json();
  const response = await page.request.post(`/api/v1${path}`, { headers: { Origin: baseURL, "X-CSRF-Token": me.csrfToken }, data: body });
  expect(response.status()).toBe(409); expect((await response.json()).error.code).toBe(code);
}
for (const [index, kind] of ["503", "network", "invalid"].entries()) {
  test(`新建结果未知先核对，班级和学生响应${kind}不自动重建`, async ({ page }) => {
    await login(page);
    const className = `结果未知${kind}-${suffix}`, number = index + 1;
    const classDialog = await fillNewClass(page, className, number);
    let classWrites = 0, studentWrites = 0;
    const unknown = async (route: import("@playwright/test").Route) => {
      const response = await route.fetch(); expect(response.status()).toBe(201);
      if (kind === "network") await route.abort("connectionreset");
      else if (kind === "invalid") await route.fulfill({ status: 201, contentType: "application/json", body: "invalid-json" });
      else await route.fulfill({ status: 503, json: { error: { code: "DEPENDENCY_UNAVAILABLE", message: "提交响应丢失" }, traceId: "00000000-0000-4000-8000-000000000033" } });
    };
    const classPath = "/api/v1/teacher/classes";
    await page.route(url => url.pathname === classPath && !url.search, async route => {
      if (route.request().method() !== "POST") return route.continue();
      classWrites++; await unknown(route);
    });
    await classDialog.getByRole("button", { name: "创建班级", exact: true }).click();
    await expect(classDialog.getByRole("alert")).toContainText("先刷新班级列表核对");
    await expect(classDialog.getByLabel("班级名称", { exact: true })).toHaveValue(className);
    expect(classWrites).toBe(1);
    const classes = await (await page.request.get(`/api/v1/teacher/classes?page=1&pageSize=20&keyword=${encodeURIComponent(className)}`)).json();
    expect(classes.total).toBe(1); const id = classes.items[0].id;
    await duplicateCreation(page, "/teacher/classes", { name: className, schoolYear: "2040-2041", gradeLevel: 5, classNumber: number }, "DUPLICATE_CLASS");
    expect(classWrites).toBe(1);
    // Querying confirmed the creation. Explicitly discard the local form before opening it.
    await classDialog.getByRole("button", { name: "取消", exact: true }).click();
    await page.getByRole("button", { name: "放弃修改", exact: true }).click();
    await page.goto(`/live/teacher/classes/${id}`);
    const name = `待核对学生${kind}-${suffix}`, account = `unknown-${kind}-${suffix}`;
    const studentDialog = await fillNewStudent(page, name, account);
    const studentPath = `/api/v1/teacher/classes/${id}/students`;
    await page.route(url => url.pathname === studentPath && !url.search, async route => {
      if (route.request().method() !== "POST") return route.continue();
      studentWrites++; await unknown(route);
    });
    await studentDialog.getByRole("button", { name: "保存", exact: true }).click();
    await expect(studentDialog.getByRole("alert")).toContainText("先刷新名单核对");
    await expect(studentDialog.getByLabel("学生姓名")).toHaveValue(name);
    await expect(studentDialog.getByLabel("学生学号")).toHaveValue(`00${account}`);
    await expect(studentDialog.getByLabel("学生初始密码")).toHaveValue(initialPassword!);
    expect(studentWrites).toBe(1);
    const students = await (await page.request.get(`${studentPath}?page=1&pageSize=20&status=all&keyword=${encodeURIComponent(name)}`)).json();
    expect(students.total).toBe(1);
    await duplicateCreation(page, `/teacher/classes/${id}/students`, { name, loginName: account, identityNumber: `01${account}`, initialPassword }, "DUPLICATE_LOGIN_NAME");
    expect(studentWrites).toBe(1);
    expect(new URL(page.url()).search).not.toContain(account);
    expect(new URL(page.url()).search).not.toContain(initialPassword!);
  });
}

test("新建结果未知同身份核验保留输入，迟到成功响应先核对不自动重建", async ({ page }) => {
  await login(page);
  const name = `同人核验新建-${suffix}`, dialog = await fillNewClass(page, name, 4);
  let release!: () => void, completed!: () => void, writes = 0;
  const gate = new Promise<void>(resolve => { release = resolve; });
  const written = new Promise<void>(resolve => { completed = resolve; });
  await page.route(url => url.pathname === "/api/v1/teacher/classes" && !url.search, async route => {
    if (route.request().method() !== "POST") return route.continue();
    writes++; const response = await route.fetch(); expect(response.status()).toBe(201);
    completed(); await gate; await route.fulfill({ response });
  });
  await dialog.getByRole("button", { name: "创建班级", exact: true }).click(); await written;
  await page.evaluate(() => { const channel = new BroadcastChannel("qingjuan-live-session"); channel.postMessage({ type: "session-changed" }); channel.close(); });
  await expect(page.getByTestId("live-identity")).toHaveCount(0); release();
  await expect(page.getByTestId("live-identity")).toBeVisible();
  await expect(dialog.getByLabel("班级名称", { exact: true })).toHaveValue(name);
  await expect(dialog.getByRole("alert")).toContainText("先刷新班级列表核对");
  const result = await (await page.request.get(`/api/v1/teacher/classes?page=1&pageSize=20&keyword=${encodeURIComponent(name)}`)).json();
  expect(result.total).toBe(1); expect(writes).toBe(1);
});
