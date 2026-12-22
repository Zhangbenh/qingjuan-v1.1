import { describe, expect, it } from "vitest";
import { activeTeacherNavigation, teacherNavigation, visibleTeacherNavigation } from "../src/live/layout/navigation";
import { canRenderLiveWorkspace } from "../src/live/layout/workspace";
import { liveHome } from "../src/live/home";

describe("真实教师空间的产品导航边界", () => {
  it("保持原产品顺序，工作台接通后所有主导航均指向真实页面", () => {
    expect(teacherNavigation.map((item) => item.id)).toEqual(["workbench", "tasks", "questions", "knowledge", "papers", "classes", "learning", "teachers", "audit"]);
    const available = teacherNavigation.filter((item) => "path" in item);
    expect(available.map((item) => item.id)).toEqual(["workbench", "tasks", "questions", "knowledge", "papers", "classes", "learning", "teachers", "audit"]);
    expect(new Set(available.map((item) => item.path)).size).toBe(available.length);
    const pending = teacherNavigation.filter((item) => !("path" in item));
    expect(pending).toEqual([]);
  });

  it("新增、编辑、班级详情沿用所属主导航，而非丢失工作位置", () => {
    expect(activeTeacherNavigation(liveHome("teacher"))?.id).toBe("workbench");
    for (const path of ["/live/teacher/questions", "/live/teacher/questions/new", "/live/teacher/questions/uuid/edit"]) expect(activeTeacherNavigation(path)?.id).toBe("questions");
    expect(activeTeacherNavigation("/live/teacher/knowledge")?.id).toBe("knowledge");
    for (const path of ["/live/teacher/papers", "/live/teacher/papers/new", "/live/teacher/papers/uuid/edit"]) expect(activeTeacherNavigation(path)?.id).toBe("papers");
    for (const path of ["/live/teacher/tasks", "/live/teacher/tasks/new", "/live/teacher/tasks/uuid/overview", "/live/teacher/tasks/uuid/collection"]) expect(activeTeacherNavigation(path)?.id).toBe("tasks");
    for (const path of ["/live/teacher/classes", "/live/teacher/classes/uuid"]) expect(activeTeacherNavigation(path)?.id).toBe("classes");
  });

  it("相似前缀、演示地址、账户和学生页面不会误选真实教师模块", () => {
    for (const path of ["/live/teacher/papers-extra", "/live/teacher/questions2", "/live/teacher/classes-archive", "/teacher/questions", "/live/account", "/live/login", "/student/tasks", "/live/teacher/tasks-old"]) expect(activeTeacherNavigation(path)).toBeUndefined();
  });

  it("导入校对由题库页面进入，批次和详情沿用我的题库导航", () => {
    expect(teacherNavigation.map((item) => item.label)).not.toContain("导入校对");
    for (const path of ["/live/teacher/questions/imports", "/live/teacher/questions/imports/batch-id"]) {
      expect(activeTeacherNavigation(path)?.id).toBe("questions");
    }
    expect(activeTeacherNavigation("/live/teacher/questions/new")?.id).toBe("questions");
    expect(activeTeacherNavigation("/live/teacher/questions/imports-old")?.id).toBe("questions");
    expect(activeTeacherNavigation("/teacher/questions/imports")).toBeUndefined();
    expect(activeTeacherNavigation("/live/student/questions/imports")).toBeUndefined();
  });

  it("路由归属优先于历史地址，侧栏与面包屑可复用同一结果", () => {
    for (const path of ["/live/teacher/learning/tasks", "/live/teacher/learning/students", "/live/teacher/learning/classes", "/live/teacher/learning/grades", "/live/teacher/learning/leaderboards", "/live/teacher/tasks/uuid/analysis"]) {
      expect(activeTeacherNavigation(path, "learning")?.id).toBe("learning");
    }
    expect(activeTeacherNavigation("/live/teacher/admin/teachers")?.id).toBe("teachers");
    expect(activeTeacherNavigation("/live/teacher/admin/audit")?.id).toBe("audit");
    expect(visibleTeacherNavigation(false).map((item) => item.id)).toEqual(["workbench", "tasks", "questions", "knowledge", "papers", "classes", "learning"]);
    expect(visibleTeacherNavigation(true).some((item) => item.id === "teachers")).toBe(true);
    expect(activeTeacherNavigation("/live/teacher/tasks/uuid/grading")?.id).toBe("tasks");
    expect(activeTeacherNavigation("/live/teacher/tasks/uuid/overview", "unknown")?.id).toBe("tasks");
    expect(activeTeacherNavigation("/teacher/learning/classes", "learning")).toBeUndefined();
    expect(activeTeacherNavigation("/live/student/tasks", "learning")).toBeUndefined();
  });
});

it("真实角色首页统一，教师进入工作台，学生仍进入我的试卷", () => {
  expect(liveHome("teacher")).toBe("/live/teacher/workbench");
  expect(liveHome("student")).toBe("/live/student/tasks");
});


describe("真实工作区挂载的身份边界", () => {
  it.each([
    ["匿名登录页允许显示", true, false, null, true],
    ["匿名账户页不挂载", false, false, null, false],
    ["退出后的教师地址不挂载匿名编辑器", false, true, null, false],
    ["已确认教师可挂载教师页，核验临时清state仍沿用principal", false, true, "teacher-a:teacher", true],
    ["切换成学生后不挂载旧教师页", false, true, "student-a:student", false],
    ["学生可挂载本人账户页", false, false, "student-a:student", true],
  ] as const)("%s", (_name, isPublic, isTeacherRoute, principal, expected) => {
    expect(canRenderLiveWorkspace(isPublic, isTeacherRoute, principal)).toBe(expected);
  });
});


it("学生专属工作区不挂载教师或匿名身份，学生可挂载",()=>{
  expect(canRenderLiveWorkspace(false,false,null,true)).toBe(false);
  expect(canRenderLiveWorkspace(false,false,"teacher:teacher",true)).toBe(false);
  expect(canRenderLiveWorkspace(false,false,"student:student",true)).toBe(true);
});
