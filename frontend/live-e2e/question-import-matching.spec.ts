import { randomBytes } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";

const teacher = { login: process.env.QINGJUAN_E2E_TEACHER_A_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_A_PASSWORD };
test.skip(process.env.QINGJUAN_E2E_DISPOSABLE !== "1" || !process.env.QINGJUAN_BACKEND_URL || !teacher.login || !teacher.password, "AI 导题入口仅在运行器创建的临时数据库中验收");
test.setTimeout(60_000);
const suffix = randomBytes(4).toString("hex");

async function login(page: Page) {
  await page.goto("/live/login");
  await page.getByLabel("账号", { exact: true }).fill(teacher.login!);
  await page.getByLabel("密码", { exact: true }).fill(teacher.password!);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page.getByTestId("live-identity")).toBeVisible();
}

test("AI 导题页展示密钥和批次，旧导入校对地址转回草稿", async ({ page }) => {
  await login(page);
  await page.goto("/live/teacher/questions");
  await page.getByRole("button", { name: "AI 导题", exact: true }).click();
  await expect(page).toHaveURL(/\/live\/teacher\/questions\/ai-import$/);
  await expect(page.getByRole("heading", { name: "AI 导题", exact: true })).toBeVisible();
  await expect(page.getByLabel("密钥名称")).toBeVisible();
  await expect(page.getByRole("button", { name: "创建密钥", exact: true })).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "名称", exact: true })).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "批次", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "批量导入", exact: true })).toHaveCount(0);

  await page.goto("/live/teacher/questions/imports/00000000-0000-4000-8000-000000000001");
  await expect(page).toHaveURL(/\/live\/teacher\/questions\?status=draft$/);
  await expect(page.getByRole("heading", { name: "题库", exact: true })).toBeVisible();
});

test("手工草稿仍可编辑确认，编辑页不再出现旧导入匹配面板", async ({ page }) => {
  await login(page);
  const state = await (await page.request.get("/api/v1/me")).json();
  const response = await page.request.post("/api/v1/teacher/questions", {
    headers: { Origin: new URL(page.url()).origin, "X-CSRF-Token": state.csrfToken },
    data: { status: "draft", defaultScore: null, content: { subject: "科学", questionType: null, stem: [{ type: "text", text: `手工草稿-${suffix}` }], options: [], blankCount: null, referenceAnswer: null, rubric: "", knowledgePointIds: [] } },
  });
  expect(response.status()).toBe(201);
  const draft = await response.json();
  await page.goto(`/live/teacher/questions/${draft.id}/edit?status=draft`);
  await expect(page.getByRole("textbox", { name: "题干文字 1", exact: true })).toHaveValue(`手工草稿-${suffix}`);
  await expect(page.getByTestId("import-matching-context")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "保存草稿", exact: true })).toBeVisible();
  await page.goto("/live/teacher/questions?status=draft");
  await expect(page.getByText(`手工草稿-${suffix}`)).toBeVisible();
});
