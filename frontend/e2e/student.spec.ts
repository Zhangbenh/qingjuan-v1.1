import { test, expect, type Page } from "@playwright/test";
import { mkdir } from "node:fs/promises";

async function freshDemo(page: Page) {
  await page.goto("/demo");
  await expect(
    page.getByRole("button", { name: /以陈老师身份进入/ }),
  ).toBeVisible();
  await page.evaluate(async () => {
    const path =
      performance
        .getEntriesByType("resource")
        .find((e) => /\/src\/data\/api\.ts(?:\?|$)/.test(e.name))?.name ||
      "/src/data/api.ts";
    const { api, demoControls } = await import(path);
    demoControls.delayMs = 20;
    await api.reset();
  });
}
async function enterStudent(page: Page, name = "李一诺") {
  await page.getByRole("combobox", { name: "选择演示学生" }).press("Enter");
  await page.getByRole("option", { name: new RegExp(name) }).click();
  await page.getByRole("button", { name: /以学生身份进入/ }).click();
  await expect(page).toHaveURL(/\/demo\/student\/tasks$/);
}
async function openAnswer(page: Page) {
  await page
    .getByTestId("student-task-task-open")
    .getByRole("button", { name: /继续答题|查看并开始/ })
    .click();
  await page.getByTestId("start-answer").click();
  await expect(page).toHaveURL(/\/demo\/student\/tasks\/task-open\/answer/);
  await expect(page.getByTestId("answer-question-1")).toBeVisible();
}

test("学生答案自动保存失败时保留输入，重试与刷新后恢复，五类题型可作答", async ({
  page,
}) => {
  await freshDemo(page);
  await enterStudent(page);
  await openAnswer(page);
  await expect(page.getByRole("navigation", { name: "教师导航" })).toHaveCount(
    0,
  );
  await expect(page.getByText("参考答案", { exact: true })).toHaveCount(0);
  await page.evaluate(async () => {
    const path =
      performance
        .getEntriesByType("resource")
        .find((e) => /\/src\/data\/api\.ts(?:\?|$)/.test(e.name))?.name ||
      "/src/data/api.ts";
    const { demoControls } = await import(path);
    demoControls.failNextWrite = true;
  });
  await page
    .getByRole("radio", { name: /水的体积/ })
    .locator("..")
    .click();
  await expect(page.getByTestId("student-save-status")).toContainText(
    "保存失败",
  );
  await expect(page.getByRole("radio", { name: /水的体积/ })).toBeChecked();
  await page.getByRole("button", { name: "重新保存", exact: true }).click();
  await expect(page.getByTestId("student-save-status")).toHaveText(
    "已保存至本机演示",
  );
  await page.reload();
  await expect(page.getByRole("radio", { name: /水的体积/ })).toBeChecked();

  await page.getByTestId("question-nav-3").click();
  await expect(page.getByRole("checkbox", { name: /重复实验/ })).toBeChecked();
  await page
    .getByRole("checkbox", { name: /随意改变多个条件/ })
    .locator("..")
    .click();
  await page.getByTestId("question-nav-5").click();
  await page
    .getByRole("radio", { name: "正确", exact: true })
    .locator("..")
    .click();
  await page.getByTestId("question-nav-7").click();
  await page
    .getByRole("textbox", { name: "第 1 空", exact: true })
    .fill("气态");
  await page.getByTestId("review-submit").click();
  const partialReview = page.getByRole("dialog", { name: "交卷前检查" });
  await expect(partialReview).toContainText("未填齐");
  await partialReview.getByRole("button", { name: "7", exact: true }).click();
  await expect(
    page.getByRole("textbox", { name: "第 1 空", exact: true }),
  ).toHaveValue("气态");
  await page
    .getByRole("textbox", { name: "第 2 空", exact: true })
    .fill("吸收");
  await page.getByTestId("question-nav-9").click();
  await page
    .getByRole("textbox", { name: "简答题答案" })
    .fill(
      "只改变纸张种类，保持大小、水量和浸泡时间相同，重复测量并记录吸水量。",
    );
  await expect(page.getByTestId("student-save-status")).toHaveText(
    "已保存至本机演示",
  );
  await page.reload();
  await expect(page.getByTestId("answer-question-9")).toBeVisible();
  await expect(page.getByRole("textbox", { name: "简答题答案" })).toHaveValue(
    /只改变纸张种类/,
  );
  await expect(page.locator(".el-loading-mask")).toHaveCount(0);

  await mkdir("test-results", { recursive: true });
  for (const size of [
    { width: 1280, height: 720 },
    { width: 1440, height: 900 },
    { width: 1920, height: 1080 },
  ]) {
    await page.setViewportSize(size);
    await expect
      .poll(() =>
        page.evaluate(
          () => document.documentElement.scrollWidth <= window.innerWidth,
        ),
      )
      .toBe(true);
    await expect
      .poll(async () => {
        const box = await page.getByTestId("review-submit").boundingBox();
        return !!box && box.y >= 0 && box.y + box.height <= size.height;
      })
      .toBe(true);
    await page.screenshot({
      path: `test-results/student-answer-${size.width}.png`,
      fullPage: true,
    });
  }
  await page.setViewportSize({ width: 1440, height: 900 });

  await page.getByTestId("review-submit").click();
  const dialog = page.getByRole("dialog", { name: "交卷前检查" });
  await expect(dialog).toContainText("未完成");
  await page.screenshot({
    path: "test-results/student-submission-check.png",
    fullPage: true,
  });
  await dialog.getByRole("button", { name: "返回检查", exact: true }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByRole("textbox", { name: "简答题答案" })).toHaveValue(
    /只改变纸张种类/,
  );
  await page.screenshot({
    path: "test-results/student-answer-1440.png",
    fullPage: true,
  });
});

test("教师结束任务后学生只读，保留草稿且不会被当作已提交", async ({ page }) => {
  await freshDemo(page);
  await enterStudent(page);
  await openAnswer(page);
  await page
    .getByRole("radio", { name: /水的体积/ })
    .locator("..")
    .click();
  await expect(page.getByTestId("student-save-status")).toHaveText(
    "已保存至本机演示",
  );
  await page.evaluate(async () => {
    const path =
      performance
        .getEntriesByType("resource")
        .find((e) => /\/src\/data\/api\.ts(?:\?|$)/.test(e.name))?.name ||
      "/src/data/api.ts";
    const { api } = await import(path);
    await api.closeTask("task-open");
  });
  await expect(page.getByText("任务已结束", { exact: true })).toBeVisible();
  await expect(page.getByRole("radio", { name: /水的体积/ })).toBeDisabled();
  await expect(page.getByTestId("review-submit")).toBeDisabled();
  await page.reload();
  await expect(page.getByRole("radio", { name: /水的体积/ })).toBeChecked();
  await expect(page.getByRole("radio", { name: /水的体积/ })).toBeDisabled();
  const saved = await page.evaluate(async () => {
    const path =
      performance
        .getEntriesByType("resource")
        .find((e) => /\/src\/data\/api\.ts(?:\?|$)/.test(e.name))?.name ||
      "/src/data/api.ts";
    const { api } = await import(path);
    const task = await api.getStudentTask("task-open", "student-4");
    return {
      status: task.attempt.status,
      answer: Object.values(task.attempt.answers)[0],
    };
  });
  expect(saved.status).toBe("draft");
  expect(saved.answer).toBe("B");
  await page.goto("/demo/student/tasks/task-open/receipt");
  await expect(
    page.getByText("这份试卷尚未提交", { exact: true }),
  ).toBeVisible();
});

test("学生入口限制任务范围，不能打开教师页面", async ({ page }) => {
  await freshDemo(page);
  await enterStudent(page, "许清越");
  await expect(page.getByTestId("student-task-task-closed")).toHaveCount(0);
  await page.goto("/demo/student/tasks/task-closed");
  await expect(
    page.getByText("这份试卷没有分配给当前学生。", { exact: true }),
  ).toBeVisible();
  await expect(page.getByTestId("start-answer")).toHaveCount(0);
  await page.goto("/demo/teacher/workbench");
  await expect(page).toHaveURL(/\/demo\?reason=/);
  await expect(page.getByText("请先选择对应的演示身份")).toBeVisible();
});
