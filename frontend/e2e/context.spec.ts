import { test, expect, type Page } from "@playwright/test";
import type { CollectionRow } from "../src/domain/types";

async function teacher(page: Page) {
  await page.goto("/demo");
  await page.getByRole("button", { name: /以陈老师身份进入/ }).waitFor();
  await page.evaluate(async () => {
    const path =
      performance
        .getEntriesByType("resource")
        .filter((e) => /\/src\/data\/api\.ts(?:\?|$)/.test(e.name))
        .at(-1)?.name || "/src/data/api.ts";
    const { api, demoControls } = await import(path);
    demoControls.delayMs = 0;
    await api.reset();
  });
  await page.getByRole("button", { name: /以陈老师身份进入/ }).click();
}

test("任务快捷入口保留班级，切换班级加载期间不能给旧学生评分，阅卷显示完整选项", async ({
  page,
}) => {
  await teacher(page);
  await page.goto("/demo/teacher/tasks/task-open/overview?classId=class-1");
  await expect(page.locator(".overview-scope")).toContainText("五年级一班");
  await expect(page.locator(".metric-grid .metric-value").first()).toHaveText(
    "6份",
  );
  await page.getByRole("button", { name: "查看收卷", exact: true }).click();
  await expect(page).toHaveURL(/collection\?classId=class-1/);
  await page.goto("/demo/teacher/tasks/task-open/overview?classId=class-1");
  await page.getByRole("button", { name: "进入阅卷", exact: true }).click();
  await expect(page).toHaveURL(/grading\?classId=class-1/);
  await expect(page.getByTestId("grading-current")).toContainText("陈知夏");
  await expect(page.getByTestId("grade-save-next")).toBeEnabled();
  await page.evaluate(async () => {
    const path =
      performance
        .getEntriesByType("resource")
        .filter((e) => /\/src\/data\/api\.ts(?:\?|$)/.test(e.name))
        .at(-1)?.name || "/src/data/api.ts";
    const { demoControls } = await import(path);
    demoControls.delayMs = 800;
  });
  await page.getByRole("combobox", { name: "阅卷班级" }).press("Enter");
  await page.getByRole("option", { name: "五年级二班", exact: true }).click();
  await expect(page.getByTestId("grade-save-next")).toBeDisabled();
  await expect(page.getByTestId("grading-current")).toContainText("孙明澈");
  await expect(page.getByTestId("grade-save-next")).toBeEnabled();
  await page
    .locator(".grading-question-nav")
    .getByRole("button", { name: "1", exact: true })
    .click();
  await expect(page.locator(".readonly-options li")).toHaveCount(4);
});

test("分析页面百分率、零分与待阅呈现一致，可从矩阵进入对应答案", async ({
  page,
}) => {
  await teacher(page);
  await page.goto("/demo/teacher/tasks/task-open/analysis");
  await expect(page.getByTestId("analysis-average")).toContainText("56.7");
  await expect(
    page
      .locator(".el-table__row")
      .first()
      .getByRole("cell", { name: "80%", exact: true }),
  ).toHaveCount(2);
  const zero: CollectionRow = await page.evaluate(async () => {
    const path =
      performance
        .getEntriesByType("resource")
        .filter((e) => /\/src\/data\/api\.ts(?:\?|$)/.test(e.name))
        .at(-1)?.name || "/src/data/api.ts";
    const { api } = await import(path);
    return (await api.getCollection("task-open")).find(
      (row: CollectionRow) => row.totalScore === 0,
    );
  });
  await page.getByRole("tab", { name: "学生 × 题目明细" }).click();
  const zeroRow = page
    .locator(".result-matrix tbody tr")
    .filter({ hasText: zero.student.name });
  await expect(zeroRow.locator("td").nth(1)).toHaveText("0");
  const pending = page
    .locator(".result-matrix tbody tr")
    .filter({ hasText: "陈知夏" });
  await expect(pending.locator("td").nth(1)).toHaveText("待阅");
  await pending.locator("td").nth(1).getByRole("button").click();
  await expect(page.getByTestId("grading-current")).toContainText("陈知夏");
});
