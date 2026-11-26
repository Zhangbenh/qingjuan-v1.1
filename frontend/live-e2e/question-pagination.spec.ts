import { pointFor } from "./knowledge-support";
import { randomBytes } from "node:crypto";
import { expect, test, type Page, type Route } from "@playwright/test";

const teacher = {
  login: process.env.QINGJUAN_E2E_TEACHER_A_LOGIN,
  password: process.env.QINGJUAN_E2E_TEACHER_A_PASSWORD,
};
test.skip(
  process.env.QINGJUAN_E2E_DISPOSABLE !== "1" ||
    !process.env.QINGJUAN_BACKEND_URL ||
    !teacher.login ||
    !teacher.password,
  "分页回归只向运行器提供的独立临时数据库写入虚构题目",
);
test.setTimeout(120_000);

type QuestionPage = {
  items: { id: string; stemPreview: string }[];
  page: number;
  pageSize: number;
  total: number;
};

function deferred() {
  let release!: () => void;
  const promise = new Promise<void>((resolve) => { release = resolve; });
  return { promise, release };
}

async function login(page: Page) {
  await page.goto("/live/login");
  await page.getByLabel("账号", { exact: true }).fill(teacher.login!);
  await page.getByLabel("密码", { exact: true }).fill(teacher.password!);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page.getByTestId("live-identity")).toBeVisible();
}

function currentPage(page: Page, expected: number, pageSize = 20) {
  return expect(page).toHaveURL((url) =>
    url.pathname === "/live/teacher/questions" &&
    url.searchParams.get("page") === String(expected) &&
    url.searchParams.get("pageSize") === String(pageSize),
  );
}

test("38道真实题库题在加载中保持分页，支持前后翻页、页码、刷新、每页数量和筛选归位", async ({ page }) => {
  await login(page);
  const suffix = randomBytes(6).toString("hex");
  const tag = `分页回归-${suffix}`, point = await pointFor(page, "科学", tag);
  const origin = new URL(page.url()).origin;
  const me = await page.request.get("/api/v1/me");
  expect(me.status()).toBe(200);
  const { csrfToken } = await me.json() as { csrfToken: string };
  const created = new Map<string, string>();
  for (let index = 1; index <= 38; index++) {
    const stem = `分页-${suffix}-第${String(index).padStart(3, "0")}题`;
    const response = await page.request.post("/api/v1/teacher/questions", {
      headers: { Origin: origin, Referer: `${origin}/live/teacher/questions`, "X-CSRF-Token": csrfToken },
      data: {
        defaultScore: 2,
        content: {
          questionType: "essay", subject: "科学", stem: [{ type: "text", text: stem }],
          options: [], blankCount: 0, referenceAnswer: "", rubric: "", knowledgePointIds: [point.id],
        },
      },
    });
    expect(response.status()).toBe(201);
    const body = await response.json() as { id: string };
    created.set(stem, body.id);
  }

  const query = new URLSearchParams({ page: "1", pageSize: "20", knowledgeNodeIds: point.id, status: "active" });
  await page.goto(`/live/teacher/questions?${query}`);
  const pagination = page.locator(".question-pagination");
  const rows = page.locator(".el-table__body-wrapper tbody tr");
  const total = pagination.locator(".el-pagination__total");
  const active = pagination.locator(".el-pager .number.is-active");
  async function displayedIds(expectedCount: number) {
    await expect(rows).toHaveCount(expectedCount);
    const stems = await rows.locator(".stem-preview").allTextContents();
    return stems.map((stem) => {
      const id = created.get(stem.trim());
      expect(id, "每行必须对应本场景创建的唯一题目").toBeTruthy();
      return id!;
    });
  }
  async function expectPage(expected: number, count: number, pageSize = 20, expectedTotal = 38) {
    await currentPage(page, expected, pageSize);
    await expect(active).toHaveText(String(expected));
    await expect(total).toHaveText(new RegExp(`共\\s*${expectedTotal}\\s*条`));
    return displayedIds(count);
  }
  async function selectPageSize(size: number) {
    await pagination.getByRole("combobox").press("Enter");
    await page.getByRole("option", { name: new RegExp(`^${size}\\s*条/页$`) }).click();
  }
  const firstPageIds = await expectPage(1, 20);
  expect(new Set(firstPageIds).size).toBe(20);

  // Fetch the real second page, then keep its response behind a controlled latch.
  // No write request is intercepted, delayed, or substituted.
  const gate = deferred();
  const finished = deferred();
  let held = false;
  let fetched: QuestionPage | undefined;
  const requestedPages: string[] = [];
  const isTaggedList = (url: URL) => url.pathname === "/api/v1/teacher/questions" && url.searchParams.get("knowledgeNodeIds") === point.id;
  const handler = async (route: Route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (request.method() !== "GET" || url.searchParams.get("page") !== "2" || url.searchParams.get("pageSize") !== "20" || held) {
      await route.continue();
      return;
    }
    held = true;
    try {
      const response = await route.fetch({ timeout: 10_000 });
      fetched = await response.json() as QuestionPage;
      await gate.promise;
      await route.fulfill({ response });
    } finally {
      finished.release();
    }
  };
  const countRead = (request: { method(): string; url(): string }) => {
    const url = new URL(request.url());
    if (request.method() === "GET" && isTaggedList(url)) requestedPages.push(url.searchParams.get("page") || "1");
  };
  page.on("request", countRead);
  await page.route(isTaggedList, handler);
  let secondPageIds: string[] = [];
  try {
    await pagination.getByRole("button", { name: "下一页", exact: true }).click();
    await expect.poll(() => fetched?.page).toBe(2);
    expect(fetched?.items).toHaveLength(18);
    expect(fetched?.total).toBe(38);
    await currentPage(page, 2);
    await expect(active).toHaveText("2");
    await expect(total).toHaveText(/共\s*38\s*条/);
    await expect(pagination.getByRole("button", { name: "下一页", exact: true })).toBeDisabled();
    await expect(pagination.getByRole("button", { name: "上一页", exact: true })).toBeDisabled();
    expect(requestedPages).toEqual(["2"]);
    gate.release();
    secondPageIds = await expectPage(2, 18);
  } finally {
    // Release even when an assertion fails, so the intercepted read cannot hang teardown.
    gate.release();
    await page.unroute(isTaggedList, handler);
    if (held) await finished.promise;
    page.off("request", countRead);
  }
  expect(secondPageIds.some((id) => firstPageIds.includes(id))).toBe(false);
  expect(new Set([...firstPageIds, ...secondPageIds])).toEqual(new Set(created.values()));

  const keyword = page.getByRole("textbox", { name: "题库关键词", exact: true });
  await keyword.fill("切回前尚未提交的搜索词");
  await rows.last().scrollIntoViewIfNeeded();
  const position = await page.evaluate(() => window.scrollY);
  expect(position).toBeGreaterThan(0);
  const returnReads: string[] = [];
  const countReturnReads = (request: { url(): string }) => {
    const path = new URL(request.url()).pathname;
    if (["/api/v1/me", "/api/v1/teacher/questions"].includes(path)) returnReads.push(path);
  };
  page.on("request", countReturnReads);
  await page.evaluate(() => {
    window.dispatchEvent(new Event("focus"));
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await expect(keyword).toHaveValue("切回前尚未提交的搜索词");
  expect(await expectPage(2, 18)).toEqual(secondPageIds);
  expect(await page.evaluate(() => window.scrollY)).toBe(position);
  expect(returnReads).toEqual([]);
  page.off("request", countReturnReads);

  await pagination.getByRole("button", { name: "上一页", exact: true }).click();
  expect(await expectPage(1, 20)).toEqual(firstPageIds);
  await pagination.locator(".el-pager .number").filter({ hasText: /^2$/ }).click();
  expect(await expectPage(2, 18)).toEqual(secondPageIds);
  await page.reload();
  expect(await expectPage(2, 18)).toEqual(secondPageIds);

  await selectPageSize(50);
  const allIds = await expectPage(1, 38, 50);
  expect(new Set(allIds)).toEqual(new Set(created.values()));
  await expect(pagination.getByRole("button", { name: "下一页", exact: true })).toBeDisabled();

  await selectPageSize(20);
  await expectPage(1, 20);
  await pagination.getByRole("button", { name: "下一页", exact: true }).click();
  await expectPage(2, 18);
  const firstStem = [...created.keys()][0]!;
  await page.getByRole("textbox", { name: "题库关键词", exact: true }).fill(firstStem);
  await page.getByRole("button", { name: "查询题目", exact: true }).click();
  expect(await expectPage(1, 1, 20, 1)).toEqual([created.get(firstStem)]);
  expect(new URL(page.url()).searchParams.get("knowledgeNodeIds")).toBe(point.id);

  await page.getByRole("textbox", { name: "题库关键词", exact: true }).fill(`无匹配-${suffix}`);
  await page.getByRole("button", { name: "查询题目", exact: true }).click();
  await expectPage(1, 0, 20, 0);
  await expect(page.getByText("没有符合条件的题目", { exact: true })).toBeVisible();
  await expect(pagination.getByRole("button", { name: "下一页", exact: true })).toBeDisabled();
});
