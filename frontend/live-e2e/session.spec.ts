import { randomBytes } from "node:crypto";
import { test, expect, type Page } from "@playwright/test";

const teacherA = { login: process.env.QINGJUAN_E2E_TEACHER_A_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_A_PASSWORD };
const teacherB = { login: process.env.QINGJUAN_E2E_TEACHER_B_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_B_PASSWORD };
const student = { login: process.env.QINGJUAN_E2E_STUDENT_LOGIN, password: process.env.QINGJUAN_E2E_STUDENT_PASSWORD };
const configured = process.env.QINGJUAN_E2E_DISPOSABLE === "1" && [teacherA, teacherB, student].every((x) => x.login && x.password);
test.skip(!configured, "仅运行于标记的临时库；全部测试凭据必须通过环境变量提供");

async function login(page: Page, credentials: { login?: string; password?: string }) {
  await page.goto("/live/login");
  await expect(page.getByRole("heading", { name: "登录青卷" })).toBeVisible();
  await page.screenshot({ path: "test-results/live-login.png", fullPage: true, animations: "disabled" });
  await page.getByLabel("账号", { exact: true }).fill(credentials.login!);
  await page.getByLabel("密码", { exact: true }).fill(credentials.password!);
  const pendingLogin = page.waitForResponse(response => response.request().method() === "POST" && new URL(response.url()).pathname === "/api/v1/auth/login");
  await page.getByRole("button", { name: "登录", exact: true }).click();
  const loginStatus = (await pendingLogin).status();
  console.log(`Login HTTP ${loginStatus}`);
  expect(loginStatus, "login HTTP status").toBe(200);
  await expect(page.getByTestId("live-identity")).toBeVisible();
  expect(new URL(page.url()).searchParams.has("password")).toBe(false);
}

test("站点根地址和旧角色地址都打开正式登录", async ({ page }) => {
  await page.goto("/");
  await expect(page).toHaveURL(/\/live\/login$/);
  await expect(page.getByRole("heading", { name: "登录青卷", exact: true })).toBeVisible();

  await page.goto("/teacher/workbench?returnTo=/teacher/questions#old");
  await expect(page).toHaveURL(/\/live\/login$/);
  await expect(page.getByRole("heading", { name: "登录青卷", exact: true })).toBeVisible();

  await page.evaluate(() => sessionStorage.setItem("qingjuan-identity", JSON.stringify({
    role: "student", studentId: "student-1",
  })));
  await page.goto("/student/tasks/example/answer?question=old#old");
  await expect(page).toHaveURL(/\/live\/login$/);
  await page.reload();
  await expect(page.getByRole("heading", { name: "登录青卷", exact: true })).toBeVisible();
  await expect(page.getByTestId("live-identity")).toHaveCount(0);
});

test("教师登录后从根地址或旧教师地址进入正式工作台", async ({ page }) => {
  await login(page, teacherA);
  await page.evaluate(() => sessionStorage.setItem("qingjuan-identity", JSON.stringify({ role: "teacher" })));

  await page.goto("/teacher/papers?status=draft#old");
  await expect(page).toHaveURL(/\/live\/teacher\/workbench$/);
  await expect(page.getByTestId("live-identity")).toContainText("验证教师甲");

  await page.goto("/");
  await expect(page).toHaveURL(/\/live\/teacher\/workbench$/);
  await expect(page.getByTestId("live-identity")).toContainText("验证教师甲");
});

test("学生登录后打开旧教师地址仍进入自己的试卷", async ({ page }) => {
  await login(page, student);
  await page.goto("/teacher/workbench");
  await expect(page).toHaveURL(/\/live\/student\/tasks$/);
  await expect(page.getByTestId("live-identity")).toContainText("学生");
});

test("教师班级范围、筛选及刷新分页来自真实服务", async ({ page }) => {
  await login(page, teacherA);
  await page.goto("/live/teacher/classes");
  await expect(page.getByRole("heading", { name: "我的班级" })).toBeVisible();
  await expect(page.getByRole("cell", { name: "验证一班", exact: true })).toBeVisible();
  await expect(page.getByRole("cell", { name: "验证二班", exact: true })).toBeVisible();
  await expect(page.getByRole("cell", { name: "独立三班", exact: true })).toHaveCount(0);
  for (const [width, height] of [[1280, 720], [1440, 900], [1920, 1080]]) {
    await page.setViewportSize({ width: width!, height: height! });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({ path: `test-results/live-classes-${width}.png`, fullPage: true, animations: "disabled" });
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByLabel("班级关键词").fill("验证一班");
  await page.getByRole("button", { name: "查询", exact: true }).click();
  await expect(page).toHaveURL(/keyword=/);
  await expect(page.getByRole("cell", { name: "验证二班", exact: true })).toHaveCount(0);
  await page.reload();
  await expect(page.getByLabel("班级关键词")).toHaveValue("验证一班");
  await expect(page.getByRole("cell", { name: "验证一班", exact: true })).toBeVisible();
  await page.goto("/live/teacher/classes?page=2&pageSize=1&status=active&scope=visible");
  await expect(page.getByRole("heading", { name: "我的班级" })).toBeVisible();
  await expect(page.locator(".el-table__body tbody tr")).toHaveCount(1);
  await page.reload();
  await expect(page).toHaveURL(/page=2/);
  await expect(page.locator(".el-table__body tbody tr")).toHaveCount(1);
});

test("两个教师看到各自班级，学生进入自己的试卷空间", async ({ browser }) => {
  const baseURL = process.env.QINGJUAN_E2E_BASE_URL || "http://127.0.0.1:5180";
  const teacherContext = await browser.newContext({ baseURL });
  const studentContext = await browser.newContext({ baseURL });
  try {
    const teacherPage = await teacherContext.newPage();
    await login(teacherPage, teacherB);
    await teacherPage.goto("/live/teacher/classes");
    await expect(teacherPage.getByRole("cell", { name: "独立三班", exact: true })).toBeVisible();
    await expect(teacherPage.getByRole("cell", { name: "验证一班", exact: true })).toHaveCount(0);
    const studentPage = await studentContext.newPage();
    await login(studentPage, student);
    await expect(studentPage).toHaveURL(/\/live\/student\/tasks$/);
    await studentPage.goto("/live/teacher/classes");
    await expect(studentPage).toHaveURL(/\/live\/student\/tasks$/);
    await expect(studentPage.getByRole("link", { name: "我的班级", exact: true })).toHaveCount(0);
    await expect(studentPage.getByRole("heading", { name: "我的试卷" })).toBeVisible();
    await studentPage.screenshot({ path: "test-results/live-student-account.png", fullPage: true, animations: "disabled" });
  } finally { await teacherContext.close(); await studentContext.close(); }

});

test("共享Cookie切换学生后，旧教师页面收到通知并清理班级数据", async ({ page, context }) => {
  await login(page, teacherA);
  await page.goto("/live/teacher/classes");
  await expect(page.getByRole("cell", { name: "验证一班", exact: true })).toBeVisible();
  const other = await context.newPage();
  await other.goto("/live/account");
  await other.getByRole("button", { name: "退出登录", exact: true }).click();
  await expect(other).toHaveURL(/\/live\/login/);
  await login(other, student);
  await page.bringToFront();
  await expect(page).toHaveURL(/\/live\/student\/tasks$/);
  await expect(page.getByTestId("live-identity")).toContainText("学生");
  await expect(page.getByRole("cell", { name: "验证一班", exact: true })).toHaveCount(0);
});

test("跨标签通知未到达时，旧教师第一次查询也不能读取新教师的数据", async ({ page, context }) => {
  await page.addInitScript(() => { Object.defineProperty(window, "BroadcastChannel", { value: undefined }); });
  await login(page, teacherA);
  await page.goto("/live/teacher/classes");
  await expect(page.getByRole("cell", { name: "验证一班", exact: true })).toBeVisible();
  const other = await context.newPage();
  await other.goto("/live/account");
  await other.getByRole("button", { name: "退出登录", exact: true }).click();
  await expect(other).toHaveURL(/\/live\/login/);
  await login(other, teacherB);
  await expect(page.getByTestId("live-identity")).toContainText("验证教师甲");
  const refused = page.waitForResponse(response => new URL(response.url()).pathname === "/api/v1/teacher/classes" && response.status() === 403);
  await page.getByRole("button", { name: "查询", exact: true }).click();
  expect(await (await refused).json()).toMatchObject({ error: { code: "CSRF_INVALID" } });
  await expect(page.getByTestId("live-identity")).toContainText("验证教师乙");
  await expect(page.getByRole("cell", { name: "独立三班", exact: true })).toBeVisible();
  await expect(page.getByRole("cell", { name: "验证一班", exact: true })).toHaveCount(0);
});

test("从带尾斜线的登录地址也能进入角色首页", async ({ page }) => {
  await page.goto("/live/login/");
  await page.getByLabel("账号", { exact: true }).fill(teacherA.login!);
  await page.getByLabel("密码", { exact: true }).fill(teacherA.password!);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/live\/teacher\/workbench$/);
});

test("改密失败保留身份；成功后旧会话退出并能用新密码登录", async ({ page, context }) => {
  await login(page, student);
  await expect(page).toHaveURL(/\/live\/student\/tasks$/);
  await page.goto("/live/account");
  const other = await context.newPage();
  await other.goto("/live/account");
  await page.getByLabel("当前密码", { exact: true }).fill(`wrong-${randomBytes(10).toString("hex")}`);
  const temporaryPassword = `E2E-${randomBytes(24).toString("hex")}`;
  await page.getByLabel("新密码", { exact: true }).fill(temporaryPassword);
  await page.getByLabel("确认新密码", { exact: true }).fill(temporaryPassword);
  await page.getByRole("button", { name: "修改密码并重新登录" }).click();
  await expect(page.getByRole("alert")).toContainText("当前密码不正确");
  await expect(page.getByTestId("live-identity")).toContainText("学生");
  let changed = false;
  let primaryFailure = false;
  try {
    await page.getByLabel("当前密码", { exact: true }).fill(student.password!);
    await page.getByLabel("新密码", { exact: true }).fill(temporaryPassword);
    await page.getByLabel("确认新密码", { exact: true }).fill(temporaryPassword);
    await page.getByRole("button", { name: "修改密码并重新登录" }).click();
    await expect(page).toHaveURL(/\/live\/login/);
    changed = true;
    await other.bringToFront();
    await expect(other).toHaveURL(/\/live\/login/);
    await login(page, { ...student, password: temporaryPassword });
  } catch (error) {
    primaryFailure = true;
    throw error;
  } finally {
    if (changed) {
      try {
        await page.goto("/live/account");
        await expect(page.getByRole("heading", { name: "我的账户" }).or(page.getByRole("heading", { name: "登录青卷" }))).toBeVisible();
        if (await page.getByRole("heading", { name: "登录青卷" }).isVisible()) {
          await login(page, { ...student, password: temporaryPassword });
          await page.goto("/live/account");
        }
        await page.getByLabel("当前密码", { exact: true }).fill(temporaryPassword);
        await page.getByLabel("新密码", { exact: true }).fill(student.password!);
        await page.getByLabel("确认新密码", { exact: true }).fill(student.password!);
        await page.getByRole("button", { name: "修改密码并重新登录" }).click();
        await expect(page).toHaveURL(/\/live\/login/);
      } catch (error) {
        if (!primaryFailure) throw error;
        console.log("Cleanup also failed; preserving the primary browser assertion.");
      }
    }
  }
});
