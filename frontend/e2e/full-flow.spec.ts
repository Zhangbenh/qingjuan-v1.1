import { test, expect, type Page } from "@playwright/test";
import { mkdir } from "node:fs/promises";

const pixelPng = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=",
  "base64",
);
async function freshTeacher(page: Page) {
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
  await page.getByRole("button", { name: /以陈老师身份进入/ }).click();
  await expect(page).toHaveURL("/demo/teacher/workbench");
}
async function capture(page: Page, name: string) {
  await expect(page.locator(".el-loading-mask")).toHaveCount(0);
  await mkdir("test-results", { recursive: true });
  await page.screenshot({ path: `test-results/${name}.png`, fullPage: true });
}

test("从新建班级、题目与配图到学生提交、教师阅卷和分析的完整流程", async ({
  page: teacher,
  context,
}) => {
  const runtimeErrors: string[] = [];
  teacher.on("pageerror", (error) => runtimeErrors.push(error.message));
  await freshTeacher(teacher);

  await teacher.getByRole("link", { name: "班级与学生", exact: true }).click();
  await teacher.getByRole("button", { name: /新建班级/ }).click();
  let dialog = teacher.getByRole("dialog", { name: "新建班级", exact: true });
  await dialog.getByPlaceholder("例如：五年级一班").fill("验收演示班");
  await dialog.getByRole("button", { name: "保存班级", exact: true }).click();
  await expect(dialog).toBeHidden();
  await teacher.getByRole("button", { name: /添加学生/ }).click();
  dialog = teacher.getByRole("dialog", { name: "添加学生", exact: true });
  await dialog.getByPlaceholder("输入虚构姓名").fill("演示小禾");
  await dialog.getByPlaceholder("学号需唯一").fill("DEMO-E2E-001");
  await dialog.getByRole("button", { name: "保存学生", exact: true }).click();
  await expect(dialog).toBeHidden();
  await expect(
    teacher.getByRole("row").filter({ hasText: "DEMO-E2E-001" }),
  ).toContainText("演示小禾");

  await teacher.getByRole("link", { name: "题库", exact: true }).click();
  await teacher.getByRole("button", { name: /新增题目/ }).click();
  dialog = teacher.getByRole("dialog", { name: "新增题目", exact: true });
  await dialog.locator(".el-select").first().click();
  await teacher.getByRole("option", { name: "简答题", exact: true }).click();
  await dialog
    .getByPlaceholder("输入题目内容，支持换行")
    .fill("【验收】比较两种纸张的吸水性，应怎样控制实验条件？");
  await dialog
    .locator(".el-form-item")
    .filter({ has: teacher.locator("label").filter({ hasText: /^参考答案/ }) })
    .locator("textarea")
    .fill("只改变纸张种类，纸张大小、水量和时间保持相同。");
  await dialog
    .getByPlaceholder("例如：控制变量 3 分，记录方法 2 分")
    .fill("只改变纸张种类 2 分；其他条件相同 3 分。");
  await dialog
    .locator("input[type=file]")
    .setInputFiles({
      name: "演示配图.png",
      mimeType: "image/png",
      buffer: pixelPng,
    });
  await dialog.getByRole("button", { name: "保存题目", exact: true }).click();
  await expect(dialog).toBeHidden();
  await teacher.getByLabel("搜索题目").fill("【验收】");
  await expect(
    teacher.getByRole("cell", { name: /含 1 张配图/ }),
  ).toBeVisible();
  await teacher.reload();
  await teacher.getByLabel("搜索题目").fill("【验收】");
  await teacher.getByRole("button", { name: "预览", exact: true }).click();
  dialog = teacher.getByRole("dialog", { name: "题目预览", exact: true });
  await expect(dialog.getByRole("img", { name: "题干配图 1" })).toBeVisible();
  await dialog.locator(".el-dialog__headerbtn").click();

  await teacher.getByRole("link", { name: "试卷", exact: true }).click();
  await teacher.getByRole("button", { name: /新建试卷/ }).click();
  await teacher
    .getByPlaceholder("例如：五年级科学 · 实验探究单元练习")
    .fill("验收 · 科学探究小练习");
  await teacher
    .getByPlaceholder("填写本次练习的学习目标或作答要求")
    .fill("一份用于验证完整操作链路的虚构练习。");
  await teacher.getByLabel("搜索可选题目").fill("【验收】");
  await teacher.getByRole("button", { name: /加入试卷/ }).click();
  await teacher.getByRole("button", { name: "保存试卷", exact: true }).click();
  await expect(teacher).toHaveURL(/\/demo\/teacher\/papers\/paper-.+\/edit$/);
  await teacher.getByRole("button", { name: "发布试卷", exact: true }).click();
  await expect(teacher).toHaveURL(/\/demo\/teacher\/publish\?paperId=/);
  await teacher
    .getByPlaceholder("学生将看到这个任务名称")
    .fill("验收 · 实验设计任务");
  await teacher
    .getByRole("checkbox", { name: /验收演示班/ })
    .locator("..")
    .click();
  await teacher
    .getByRole("button", { name: "确认发布任务", exact: true })
    .click();
  await expect(teacher).toHaveURL(/\/demo\/teacher\/tasks\/task-.+\/overview$/);
  const taskId = teacher.url().split("/tasks/")[1]!.split("/")[0]!;

  const student = await context.newPage();
  student.on("pageerror", (error) => runtimeErrors.push(error.message));
  await student.goto("/demo");
  await student.getByRole("combobox", { name: "选择演示学生" }).press("Enter");
  await student.getByRole("option", { name: /演示小禾/ }).click();
  await student.getByRole("button", { name: /以学生身份进入/ }).click();
  await student
    .getByTestId(`student-task-${taskId}`)
    .getByRole("button", { name: /查看并开始/ })
    .click();
  await student.getByTestId("start-answer").click();
  await expect(student.getByRole("img", { name: "题干配图 1" })).toBeVisible();
  await student
    .getByRole("textbox", { name: "简答题答案" })
    .fill(
      "只改变纸张种类，纸张大小、水量和浸泡时间保持相同，重复实验并记录吸水量。",
    );
  await expect(student.getByTestId("student-save-status")).toHaveText(
    "已保存至本机演示",
  );
  await student.reload();
  await expect(
    student.getByRole("textbox", { name: "简答题答案" }),
  ).toHaveValue(/只改变纸张种类/);
  await expect(student.getByRole("img", { name: "题干配图 1" })).toBeVisible();
  await expect(student.getByText("参考答案", { exact: true })).toHaveCount(0);
  await capture(student, "full-flow-student-answer");
  await student.getByTestId("review-submit").click();
  await student.getByTestId("confirm-submit").click();
  await expect(student.getByTestId("submission-receipt")).toBeVisible();
  await student.reload();
  await expect(student.getByTestId("submission-receipt")).toBeVisible();

  await teacher.getByRole("link", { name: "收卷", exact: true }).click();
  const studentRow = teacher.getByRole("row").filter({ hasText: "演示小禾" });
  await expect(studentRow).toContainText("已提交");
  await expect(studentRow).toContainText("待阅");
  await studentRow
    .getByRole("button", { name: "进入阅卷", exact: true })
    .click();
  await expect(teacher.getByTestId("grading-current")).toContainText(
    "演示小禾",
  );
  await teacher.getByTestId("grade-score").locator("input").fill("4");
  await teacher
    .getByTestId("grade-comment")
    .fill("能说明关键控制条件，表达清楚。");
  await teacher.getByTestId("grade-save").click();
  await expect
    .poll(() =>
      teacher.evaluate(async (id) => {
        const path =
          performance
            .getEntriesByType("resource")
            .find((e) => /\/src\/data\/api\.ts(?:\?|$)/.test(e.name))?.name ||
          "/src/data/api.ts";
        const { api } = await import(path);
        const a = await api.getAnalysis(id);
        return a.stats.average;
      }, taskId),
    )
    .toBe(4);
  await expect(teacher.getByTestId("grade-save")).toBeEnabled();
  await teacher.getByRole("link", { name: "分析", exact: true }).click();
  await expect(teacher.getByTestId("analysis-average")).toContainText("4");
  await teacher
    .getByRole("tab", { name: "学生 × 题目明细", exact: true })
    .click();
  await expect(
    teacher.getByRole("row").filter({ hasText: "演示小禾" }),
  ).toContainText("4");
  await capture(teacher, "full-flow-analysis");
  await teacher
    .getByRole("row")
    .filter({ hasText: "演示小禾" })
    .getByRole("button", { name: "4", exact: true })
    .last()
    .click();
  await expect(teacher.getByTestId("grading-current")).toContainText(
    "演示小禾",
  );
  await expect(teacher.getByTestId("grade-score").locator("input")).toHaveValue(
    "4.00",
  );
  expect(runtimeErrors).toEqual([]);
});

test("教师工作台与阅卷在三个桌面尺寸下不溢出，保存操作保持可见", async ({
  page,
}) => {
  await freshTeacher(page);
  for (const size of [
    { width: 1280, height: 720 },
    { width: 1440, height: 900 },
    { width: 1920, height: 1080 },
  ]) {
    await page.setViewportSize(size);
    await page.goto("/demo/teacher/workbench");
    await expect(page.getByText("最近的试卷任务")).toBeVisible();
    await expect
      .poll(() =>
        page.evaluate(
          () => document.documentElement.scrollWidth <= window.innerWidth,
        ),
      )
      .toBe(true);
    await capture(page, `dashboard-${size.width}`);
    await page.goto("/demo/teacher/tasks/task-open/grading");
    await expect(page.getByTestId("grading-current")).toBeVisible();
    const action = page.getByTestId("grade-save-next");
    await expect(action).toBeVisible();
    await expect
      .poll(async () => {
        const box = await action.boundingBox();
        return !!box && box.y >= 0 && box.y + box.height <= size.height;
      })
      .toBe(true);
    await expect
      .poll(() =>
        page.evaluate(
          () => document.documentElement.scrollWidth <= window.innerWidth,
        ),
      )
      .toBe(true);
    await capture(page, `grading-${size.width}`);
  }
});

test("评分草稿可刷新恢复，未保存切换可取消或放弃，保存失败不跳过待阅答案", async ({
  page,
}) => {
  await freshTeacher(page);
  const gradingUrl =
    "/demo/teacher/tasks/task-open/grading?mode=question&questionId=paper-100-q-blank-1&filter=pending";
  await page.goto(gradingUrl);
  await expect(page.getByTestId("grading-current")).toContainText("陈知夏");
  await page.getByTestId("grade-score").locator("input").fill("6");
  await page.getByTestId("grade-comment").fill("草稿：第一空准确。");
  await expect(
    page.getByText("草稿已保留，尚未确认评分", { exact: true }).first(),
  ).toBeVisible();
  page.once("dialog", (dialog) => dialog.accept());
  await page.reload();
  await expect(page.getByTestId("grade-score").locator("input")).toHaveValue(
    "6.00",
  );
  await expect(page.getByTestId("grade-comment")).toHaveValue(
    "草稿：第一空准确。",
  );
  await page.getByRole("link", { name: "收卷", exact: true }).click();
  let decision = page.getByRole("dialog", { name: "当前评分尚未确认保存" });
  await expect(
    decision.getByRole("button", { name: "保存后切换", exact: true }),
  ).toBeVisible();
  await decision.getByRole("button", { name: "取消", exact: true }).click();
  await expect(page).toHaveURL(/\/grading\?/);
  await page.getByRole("link", { name: "收卷", exact: true }).click();
  decision = page.getByRole("dialog", { name: "当前评分尚未确认保存" });
  await decision.getByRole("button", { name: "放弃修改", exact: true }).click();
  await expect(page).toHaveURL(/\/collection/);
  await page.goto(gradingUrl);
  await expect(page.getByTestId("grade-score").locator("input")).toHaveValue(
    "",
  );
  await page.getByTestId("grade-score").locator("input").fill("6");
  await page.getByTestId("grade-comment").fill("正式评分反馈。");
  await expect(
    page.getByText("草稿已保留，尚未确认评分", { exact: true }).first(),
  ).toBeVisible();
  await page.evaluate(async () => {
    const path =
      performance
        .getEntriesByType("resource")
        .find((e) => /\/src\/data\/api\.ts(?:\?|$)/.test(e.name))?.name ||
      "/src/data/api.ts";
    const { demoControls } = await import(path);
    demoControls.failNextWrite = true;
  });
  await page.getByTestId("grade-save-next").click();
  await expect(
    page.getByText("模拟保存失败：当前输入仍保留，请重试。", { exact: true }),
  ).toBeVisible();
  await expect(page.getByTestId("grading-current")).toContainText("陈知夏");
  await expect(page.getByTestId("grade-score").locator("input")).toHaveValue(
    "6.00",
  );
  await page.getByTestId("grade-save-next").click();
  await expect(page.getByTestId("grading-current")).toContainText("孙明澈");
  await expect(page.getByTestId("grading-current")).toContainText("水蒸发");
  const grade = await page.evaluate(async () => {
    const path =
      performance
        .getEntriesByType("resource")
        .find((e) => /\/src\/data\/api\.ts(?:\?|$)/.test(e.name))?.name ||
      "/src/data/api.ts";
    const { api } = await import(path);
    const entries = await api.getGradeEntries("task-open");
    return entries.find(
      (e: any) =>
        e.student.id === "student-2" && e.question.id === "paper-100-q-blank-1",
    ).grade.score;
  });
  expect(grade).toBe(6);
});
