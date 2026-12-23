import { describe, expect, it } from "vitest";
import { keepReturnTo, resolveReturnTo, returnToLabel, validTeacherReturnTo, withReturnTo } from "../src/live/navigation/return-to";

const fallback = { to: "/live/teacher/learning/students", label: "← 返回学生选择" };

describe("教师页 returnTo 校验与回跳标签", () => {
  it("接受内部教师路径并保留筛选参数", () => {
    const value = "/live/teacher/learning/leaderboards?scope=class&days=30&subject=科学";
    expect(validTeacherReturnTo(value)).toBe(value);
    expect(resolveReturnTo({ returnTo: value }, fallback, "/live/teacher/learning/students/abc")).toEqual({
      to: value,
      label: "← 返回学生榜单",
    });
  });

  it.each([
    "https://evil.com",
    "//evil.com",
    "//evil.com/live/teacher/workbench",
    "javascript:alert(1)",
    "/live/teacher/learning/leaderboards#hash",
    "/live/student/tasks",
    "/live/login",
    "\\live\\teacher\\tasks",
    "",
    `/live/teacher/${"a".repeat(2100)}`,
  ])("拒绝不安全或过长的 returnTo：%s", (value) => {
    expect(validTeacherReturnTo(value)).toBeNull();
    expect(resolveReturnTo({ returnTo: value }, fallback)).toEqual(fallback);
  });

  it("拒绝指向当前路径的自环，缺省或非法时回落到页面默认上级", () => {
    const current = "/live/teacher/learning/students/11111111-1111-4111-8111-111111111111";
    expect(validTeacherReturnTo(`${current}?subject=科学`, current)).toBeNull();
    expect(resolveReturnTo({}, fallback, current)).toEqual(fallback);
    expect(resolveReturnTo({ returnTo: "https://evil.com" }, fallback, current)).toEqual(fallback);
  });

  it.each([
    ["/live/teacher/learning/leaderboards", "← 返回学生榜单"],
    ["/live/teacher/learning/classes/11111111-1111-4111-8111-111111111111", "← 返回班级分析"],
    ["/live/teacher/learning/grades?grade=5", "← 返回年级分析"],
    ["/live/teacher/learning/students", "← 返回学生选择"],
    ["/live/teacher/learning/tasks?page=2", "← 返回任务选择"],
    ["/live/teacher/tasks?keyword=周练", "← 全部试卷任务"],
    ["/live/teacher/papers?status=draft", "← 我的试卷"],
    ["/live/teacher/workbench", "← 返回工作台"],
    ["/live/teacher", "← 返回工作台"],
    ["/live/teacher/tasks/11111111-1111-4111-8111-111111111111/collection", "← 返回收卷名单"],
    ["/live/teacher/tasks/11111111-1111-4111-8111-111111111111/overview", "← 返回任务概览"],
    ["/live/teacher/classes?keyword=五", "← 班级"],
    ["/live/teacher/questions/imports?page=2", "← 导入批次"],
  ])("从路径推导中文回跳文案 %s", (path, label) => {
    expect(returnToLabel(path)).toBe(label);
  });

  it("withReturnTo 把当前 fullPath 写入目标，keepReturnTo 在同页改写查询时保留来源", () => {
    expect(withReturnTo("/live/teacher/tasks/new", { fullPath: "/live/teacher/papers?page=2" })).toEqual({
      path: "/live/teacher/tasks/new",
      query: { returnTo: "/live/teacher/papers?page=2" },
    });
    expect(withReturnTo({ path: "/live/teacher/learning/students/1", query: { subject: "科学" } }, { fullPath: "/live/teacher/learning/leaderboards?days=90" })).toEqual({
      path: "/live/teacher/learning/students/1",
      query: { subject: "科学", returnTo: "/live/teacher/learning/leaderboards?days=90" },
    });
    expect(keepReturnTo({ classId: "c1" }, { returnTo: "/live/teacher/tasks?page=3" })).toEqual({
      classId: "c1",
      returnTo: "/live/teacher/tasks?page=3",
    });
    expect(keepReturnTo({ classId: "c1" }, { returnTo: "https://evil.com" })).toEqual({ classId: "c1" });
  });
});
