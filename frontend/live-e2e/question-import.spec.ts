import { expect, test, type Page } from "@playwright/test";

const teacher = { login: process.env.QINGJUAN_E2E_TEACHER_A_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_A_PASSWORD };
test.skip(process.env.QINGJUAN_E2E_DISPOSABLE !== "1" || !process.env.QINGJUAN_BACKEND_URL || !teacher.login || !teacher.password, "题库入口回归仅使用运行器提供的独立临时数据库和虚构账号");
test.setTimeout(60_000);

async function login(page: Page) {
  await page.goto("/live/login");
  await page.getByLabel("账号", { exact: true }).fill(teacher.login!);
  await page.getByLabel("密码", { exact: true }).fill(teacher.password!);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page.getByTestId("live-identity")).toBeVisible();
}

test("题库只保留 AI 导题和新增题目，旧批量导入入口关闭", async ({ page }) => {
  await login(page);
  await page.goto("/live/teacher/questions");
  await expect(page.getByRole("heading", { name: "题库", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "AI 导题", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "新增题目", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "批量导入", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "导入校对", exact: true })).toHaveCount(0);
  await expect(page.getByRole("dialog", { name: "批量导入题目", exact: true })).toHaveCount(0);

  const state = await (await page.request.get("/api/v1/me")).json();
  const disabled = await page.request.post("/api/v1/teacher/questions/import", {
    headers: { Origin: new URL(page.url()).origin, "X-CSRF-Token": state.csrfToken },
  });
  expect(disabled.status()).toBe(410);
  expect(await disabled.json()).toMatchObject({ error: { code: "QUESTION_IMPORT_DISABLED" } });

  await page.goto("/live/teacher/questions/imports");
  await expect(page).toHaveURL(/\/live\/teacher\/questions\?status=draft$/);
  await expect(page.getByRole("heading", { name: "题库", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "AI 导题", exact: true }).click();
  await expect(page.getByRole("heading", { name: "AI 导题", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "导题密钥", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "导题批次", exact: true })).toBeVisible();
});

test("待校对草稿仍可从题库筛选打开", async ({ page }) => {
  await login(page);
  await page.goto("/live/teacher/questions?status=draft");
  await expect(page.getByRole("heading", { name: "题库", exact: true })).toBeVisible();
  await expect(page.getByRole("combobox", { name: "题目状态筛选", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "AI 导题", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "新增题目", exact: true })).toBeVisible();
});
