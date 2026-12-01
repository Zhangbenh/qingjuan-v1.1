import { expect, test, type Page } from "@playwright/test";
import type { GradeEntry } from "../src/domain/types";

const blank1 = "paper-100-q-blank-1";
const attempt2 = "attempt-task-open-student-2";
const attempt8 = "attempt-task-open-student-8";
const current = (page: Page) => page.getByTestId("grading-current");
const score = (page: Page) =>
  page.getByTestId("grade-score").getByRole("spinbutton");
const comment = (page: Page) => page.getByTestId("grade-comment");
const row = (page: Page, name: string) =>
  page.locator(".queue-list").getByRole("button", { name: new RegExp(name) });

async function setup(page: Page, mode: "student" | "question" = "question") {
  await page.goto("/demo");
  await expect(
    page.getByRole("button", { name: /以陈老师身份进入/ }),
  ).toBeVisible();
  await page.evaluate(async () => {
    const path =
      performance
        .getEntriesByType("resource")
        .filter((e) => /\/src\/data\/api\.ts(?:\?|$)/.test(e.name))
        .at(-1)?.name || "/src/data/api.ts";
    const { api, demoControls } = await import(path);
    demoControls.delayMs = 0;
    demoControls.failNextWrite = false;
    await api.reset();
    sessionStorage.setItem(
      "qingjuan-identity",
      JSON.stringify({ role: "teacher" }),
    );
  });
  await page.goto(
    `/demo/teacher/tasks/task-open/grading?mode=${mode}&filter=pending&attemptId=${attempt2}&questionId=${blank1}`,
  );
  await expect(current(page)).toContainText("陈知夏");
  await expect(page.getByText("8 道答案待阅", { exact: true })).toBeVisible();
}
async function setScore(page: Page, value: number) {
  await score(page).fill(String(value));
  await score(page).press("Tab");
}
async function readEntries(page: Page): Promise<GradeEntry[]> {
  return page.evaluate(async () => {
    const path =
      performance
        .getEntriesByType("resource")
        .filter((e) => /\/src\/data\/api\.ts(?:\?|$)/.test(e.name))
        .at(-1)?.name || "/src/data/api.ts";
    const { api } = await import(path);
    return api.getGradeEntries("task-open");
  });
}

test("按题连续阅卷处理两个待阅答案，队列移除后不会跳项", async ({ page }) => {
  await setup(page);
  await expect(page.locator(".queue-list>button")).toHaveCount(2);
  await setScore(page, 7);
  await page.getByTestId("grade-save-next").click();
  await expect(current(page)).toContainText("孙明澈");
  await expect(page).toHaveURL(new RegExp(`attemptId=${attempt8}`));
  await expect(page.locator(".queue-list>button")).toHaveCount(1);
  await expect(page.getByText("7 道答案待阅", { exact: true })).toBeVisible();
  await setScore(page, 8);
  await page.getByTestId("grade-save-next").click();
  await expect(
    page.getByText("当前队列已处理完成", { exact: true }),
  ).toBeVisible();
  await expect(page.locator(".queue-list>button")).toHaveCount(0);
  await expect(page.getByText("6 道答案待阅", { exact: true })).toBeVisible();
  const entries = await readEntries(page);
  expect(
    entries.find((v) => v.attempt.id === attempt2 && v.question.id === blank1)
      ?.grade?.score,
  ).toBe(7);
  expect(
    entries.find((v) => v.attempt.id === attempt8 && v.question.id === blank1)
      ?.grade?.score,
  ).toBe(8);
});

test("按学生保存并继续先批完该生四道人工题，再进入下一位学生", async ({
  page,
}) => {
  await setup(page, "student");
  const questions = [
    "paper-100-q-blank-1",
    "paper-100-q-blank-2",
    "paper-100-q-essay-1",
    "paper-100-q-essay-2",
  ];
  const scores = [8, 8, 12, 12];
  for (let index = 0; index < questions.length; index++) {
    await expect(current(page)).toContainText("陈知夏");
    await expect(page).toHaveURL(new RegExp(`questionId=${questions[index]}`));
    await setScore(page, scores[index]!);
    await page.getByTestId("grade-save-next").click();
  }
  await expect(current(page)).toContainText("孙明澈");
  await expect(page).toHaveURL(new RegExp(`questionId=${blank1}`));
  await expect(page.locator(".queue-list>button")).toHaveCount(1);
  const entries = await readEntries(page);
  for (let index = 0; index < questions.length; index++)
    expect(
      entries.find(
        (v) => v.attempt.id === attempt2 && v.question.id === questions[index],
      )?.grade?.score,
    ).toBe(scores[index]);
  const stats = await page.evaluate(async () => {
    const path =
      performance
        .getEntriesByType("resource")
        .filter((e) => /\/src\/data\/api\.ts(?:\?|$)/.test(e.name))
        .at(-1)?.name || "/src/data/api.ts";
    const { api } = await import(path);
    return (await api.getAnalysis("task-open")).stats;
  });
  expect(stats).toMatchObject({ pending: 1, graded: 4 });
});

test("未确认评分切换提供取消、放弃修改和保存后切换，分别遵守选择", async ({
  page,
}) => {
  await setup(page);
  await setScore(page, 4);
  await comment(page).fill("这份输入应该保留，直到决定如何切换。");
  await row(page, "孙明澈").click();
  const dialog = page.getByRole("dialog", { name: "当前评分尚未确认保存" });
  await expect(dialog).toBeVisible();
  for (const label of ["取消", "放弃修改", "保存后切换"])
    await expect(
      dialog.getByRole("button", { name: label, exact: true }),
    ).toBeVisible();
  await dialog.getByRole("button", { name: "取消", exact: true }).click();
  await expect(current(page)).toContainText("陈知夏");
  await expect(score(page)).toHaveValue(/^4(?:\.0+)?$/);
  await row(page, "孙明澈").click();
  await dialog.getByRole("button", { name: "放弃修改", exact: true }).click();
  await expect(current(page)).toContainText("孙明澈");
  await expect(score(page)).toHaveValue("");
  let entries = await readEntries(page);
  const discarded = entries.find(
    (v) => v.attempt.id === attempt2 && v.question.id === blank1,
  )!;
  expect(discarded.draft).toBeUndefined();
  expect(discarded.grade).toBeUndefined();
  await setScore(page, 6);
  await row(page, "陈知夏").click();
  await dialog.getByRole("button", { name: "保存后切换", exact: true }).click();
  await expect(current(page)).toContainText("陈知夏");
  entries = await readEntries(page);
  expect(
    entries.find((v) => v.attempt.id === attempt8 && v.question.id === blank1)
      ?.grade?.score,
  ).toBe(6);
});

test("刷新恢复未确认评分草稿，草稿不会减少待阅数量", async ({ page }) => {
  await setup(page);
  await setScore(page, 3);
  await comment(page).fill("刷新后仍然存在的评分草稿");
  await expect(
    page.getByText("草稿已保留，尚未确认评分", { exact: true }).first(),
  ).toBeVisible();
  await expect(page.getByText("8 道答案待阅", { exact: true })).toBeVisible();
  const before = (await readEntries(page)).find(
    (v) => v.attempt.id === attempt2 && v.question.id === blank1,
  )!;
  expect(before.grade).toBeUndefined();
  expect(before.draft?.score).toBe(3);
  page.once("dialog", (dialog) => dialog.accept());
  await page.reload();
  await expect(current(page)).toContainText("陈知夏");
  await expect(score(page)).toHaveValue(/^3(?:\.0+)?$/);
  await expect(comment(page)).toHaveValue("刷新后仍然存在的评分草稿");
  await expect(
    page.getByText("已恢复未确认的评分草稿", { exact: true }).first(),
  ).toBeVisible();
  await expect(page.getByText("8 道答案待阅", { exact: true })).toBeVisible();
});

test("保存失败保持当前学生和得分，重试成功后才进入下一份", async ({ page }) => {
  await setup(page);
  await setScore(page, 5);
  await page.evaluate(async () => {
    const path =
      performance
        .getEntriesByType("resource")
        .filter((e) => /\/src\/data\/api\.ts(?:\?|$)/.test(e.name))
        .at(-1)?.name || "/src/data/api.ts";
    const { demoControls } = await import(path);
    demoControls.failNextWrite = true;
  });
  await page.getByTestId("grade-save-next").click();
  await expect(page.getByText(/模拟保存失败/)).toBeVisible();
  await expect(current(page)).toContainText("陈知夏");
  await expect(score(page)).toHaveValue(/^5(?:\.0+)?$/);
  await expect(page).toHaveURL(new RegExp(`attemptId=${attempt2}`));
  expect(
    (await readEntries(page)).find(
      (v) => v.attempt.id === attempt2 && v.question.id === blank1,
    )?.grade,
  ).toBeUndefined();
  await page.getByTestId("grade-save-next").click();
  await expect(current(page)).toContainText("孙明澈");
  expect(
    (await readEntries(page)).find(
      (v) => v.attempt.id === attempt2 && v.question.id === blank1,
    )?.grade?.score,
  ).toBe(5);
});

test("快速切换后评分仍绑定正确作答，1280 桌面保存栏可见", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 });
  await setup(page);
  await row(page, "孙明澈").click();
  await expect(page).toHaveURL(new RegExp(`attemptId=${attempt8}`));
  await row(page, "陈知夏").click();
  await expect(page).toHaveURL(new RegExp(`attemptId=${attempt2}`));
  await setScore(page, 9);
  await page.getByTestId("grade-save").click();
  await expect(page.getByText("7 道答案待阅", { exact: true })).toBeVisible();
  const entries = await readEntries(page);
  expect(
    entries.find((v) => v.attempt.id === attempt2 && v.question.id === blank1)
      ?.grade?.score,
  ).toBe(9);
  expect(
    entries.find((v) => v.attempt.id === attempt8 && v.question.id === blank1)
      ?.grade,
  ).toBeUndefined();
  const box = await page.getByTestId("grade-save-next").boundingBox();
  expect(box).not.toBeNull();
  expect(box!.y).toBeGreaterThanOrEqual(0);
  expect(box!.y + box!.height).toBeLessThanOrEqual(720);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({
    path: "artifacts/grading-qa/grading-1280.png",
    fullPage: true,
  });
});
