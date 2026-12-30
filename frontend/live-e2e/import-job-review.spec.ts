import { expect, test, type Page } from "@playwright/test";

const credentials = {
  login: process.env.QINGJUAN_E2E_TEACHER_A_LOGIN,
  password: process.env.QINGJUAN_E2E_TEACHER_A_PASSWORD,
};
test.skip(process.env.QINGJUAN_E2E_DISPOSABLE !== "1" || !process.env.QINGJUAN_BACKEND_URL || !credentials.login || !credentials.password, "旧导入入口回归仅在运行器的隔离库执行");
test.setTimeout(60_000);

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

test("题库不再提供导入校对入口，旧批次地址转回待校对草稿", async ({ page }) => {
  await login(page);
  await page.goto("/live/teacher/workbench");
  const navigation = page.getByRole("navigation", { name: "真实服务导航", exact: true });
  await expect(navigation.getByRole("link", { name: "导入校对", exact: true })).toHaveCount(0);
  await navigation.getByRole("link", { name: "题库", exact: true }).click();
  await expect(page.getByRole("heading", { name: "题库", exact: true })).toBeVisible();
  await expect(page.getByRole("main").getByRole("link", { name: "导入校对", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "AI 导题", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "新增题目", exact: true })).toBeVisible();

  await page.goto("/live/teacher/questions/imports");
  await expect(page).toHaveURL(/\/live\/teacher\/questions\?status=draft$/);
  await page.goto("/live/teacher/questions/imports/00000000-0000-4000-8000-000000000001?reviewView=draft");
  await expect(page).toHaveURL(/\/live\/teacher\/questions\?status=draft$/);
  await expect(page.getByTestId("import-review-summary")).toHaveCount(0);
  await expect(page.getByRole("combobox", { name: "题目状态筛选", exact: true })).toBeVisible();
});

test("登录返回地址不能跳转外站，学生登录不能恢复教师审核页", async ({ browser }) => {
  const student = { login: process.env.QINGJUAN_E2E_STUDENT_LOGIN, password: process.env.QINGJUAN_E2E_STUDENT_PASSWORD };
  test.skip(!student.login || !student.password, "学生权限回归需要隔离学生凭据");
  const baseURL = process.env.QINGJUAN_E2E_BASE_URL || "http://127.0.0.1:5180";
  const cases = [
    { account: credentials, target: "https://example.invalid/steal", expected: "/live/teacher/workbench" },
    { account: student, target: "/live/teacher/questions/imports/00000000-0000-4000-8000-000000000001?reviewView=draft", expected: "/live/student/tasks" },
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
  await expect(navigation.getByRole("link", { name: "题库", exact: true })).toBeVisible();
  await expect(navigation.getByRole("link", { name: "导入校对", exact: true })).toHaveCount(0);
});
