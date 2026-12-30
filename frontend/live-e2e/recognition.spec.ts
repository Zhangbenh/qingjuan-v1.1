import { randomBytes } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";

const teacher = { login: process.env.QINGJUAN_E2E_TEACHER_A_LOGIN, password: process.env.QINGJUAN_E2E_TEACHER_A_PASSWORD };
test.skip(process.env.QINGJUAN_E2E_DISPOSABLE !== "1" || !process.env.QINGJUAN_BACKEND_URL || !teacher.login || !teacher.password, "只在隔离后端验证归档边界与草稿保存");
const suffix = randomBytes(4).toString("hex");

async function login(page: Page) {
  await page.goto("/live/login");
  await page.getByLabel("账号", { exact: true }).fill(teacher.login!);
  await page.getByLabel("密码", { exact: true }).fill(teacher.password!);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page.getByTestId("live-identity")).toBeVisible();
}

test("题库只开放 AI 导题与手工录题，旧识题地址返回草稿列表且没有识题请求", async ({ page }) => {
  const recognitionRequests: string[] = [];
  page.on("request", (request) => { if (request.url().includes("/api/v1/teacher/question-recognitions")) recognitionRequests.push(request.url()); });
  await login(page);
  await page.goto("/live/teacher/questions");
  await expect(page.getByRole("button", { name: "AI 导题", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "新增题目", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "批量导入", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "导入校对", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "图片识题", exact: true })).toHaveCount(0);
  for (const path of ["/live/teacher/questions/recognitions", "/live/teacher/questions/recognitions/00000000-0000-4000-8000-000000000001", "/live/teacher/questions/imports"]) {
    await page.goto(path);
    await expect(page).toHaveURL(/\/live\/teacher\/questions\?status=draft$/);
    await expect(page.getByRole("heading", { name: "题库", exact: true })).toBeVisible();
  }
  expect(recognitionRequests).toEqual([]);
});

test("已有草稿忽略旧识题上下文，仍能保存手工修改", async ({ page }) => {
  await login(page);
  const state = await (await page.request.get("/api/v1/me")).json();
  const response = await page.request.post("/api/v1/teacher/questions", {
    headers: { Origin: new URL(page.url()).origin, "X-CSRF-Token": state.csrfToken },
    data: { status: "draft", defaultScore: null, content: { subject: "科学", questionType: null, stem: [{ type: "text", text: `归档校对-${suffix}` }], options: [], blankCount: null, referenceAnswer: null, rubric: "", knowledgePointIds: [] } },
  });
  expect(response.status()).toBe(201);
  const draft = await response.json();
  const path = `/api/v1/teacher/questions/${draft.id}`;
  await page.route(`**${path}`, async (route) => {
    if (route.request().method() !== "GET") return route.continue();
    const result = await route.fetch();
    const current = await result.json();
    await route.fulfill({ response: result, json: { ...current, recognition: { jobId: draft.id, fileId: draft.id, quality: { status: "blocked" } } } });
  });
  const requests: string[] = [];
  page.on("request", (request) => { if (request.url().includes("/teacher/question-recognitions")) requests.push(request.url()); });
  await page.goto(`/live/teacher/questions/${draft.id}/edit?status=draft`);
  await expect(page.getByRole("textbox", { name: "题干文字 1", exact: true })).toHaveValue(`归档校对-${suffix}`);
  await expect(page.locator(".recognition-context")).toHaveCount(0);
  await expect(page.getByRole("button", { name: /原图|重新推荐|识别建议/ })).toHaveCount(0);
  await page.getByRole("textbox", { name: "题干文字 1", exact: true }).fill(`手工修改-${suffix}`);
  const saved = page.waitForResponse((r) => new URL(r.url()).pathname === path && r.request().method() === "PUT");
  await page.getByRole("button", { name: "保存草稿", exact: true }).click();
  const record = await saved;
  expect(record.status()).toBe(200);
  expect(record.request().postDataJSON()).not.toHaveProperty("qualityReview");
  expect((await record.json()).content.stem[0].text).toBe(`手工修改-${suffix}`);
  await expect(page.getByText("已保存并重新读取。", { exact: true })).toBeVisible();
  expect(requests).toEqual([]);
});
