import { describe, expect, it } from "vitest";
import { gradingEntry } from "../src/live/tasks/grading-entry";
import { task } from "./task-support";

describe("任务级阅卷入口", () => {
  it("没有提交时禁用，不把未开始或答题草稿当作可阅答卷", () => {
    expect(gradingEntry(task())).toMatchObject({ available: false, label: "暂无可阅答卷" });
  });
  it("有待阅时直达全任务待阅，不带列表中的班级或旧答案筛选", () => {
    const value = task();
    Object.assign(value.progress, { submitted: 2, pending: 1, graded: 1 });
    expect(gradingEntry(value)).toEqual({
      available: true,
      label: "开始阅卷 · 1人待阅",
      target: { path: `/live/teacher/tasks/${value.taskId}/grading`, query: { mode: "student", reviewStatus: "pending" } },
    });
  });
  it("已交且全部阅完进入全部复核；任务关闭后入口仍可使用", () => {
    const value = task();
    value.status = "closed";
    Object.assign(value.progress, { submitted: 2, pending: 0, graded: 2 });
    expect(gradingEntry(value)).toMatchObject({ available: true, label: "查看与复核", target: { query: { reviewStatus: "all" } } });
  });
});
