import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { effectScope, nextTick, reactive, type EffectScope } from "vue";
import { uuid } from "./task-support";

const ctx = vi.hoisted(() => ({
  route: {} as any,
  session: {} as any,
  api: {} as any,
  roster: {} as any,
  replace: vi.fn(),
}));
vi.mock("vue-router", () => ({ useRoute: () => ctx.route, useRouter: () => ({ replace: ctx.replace }) }));
vi.mock("../src/live/session", () => ({ useLiveSession: () => ctx.session }));
vi.mock("../src/live/tasks/api", () => ({ useTaskApi: () => ctx.api }));
vi.mock("../src/live/papers/api", () => ({ usePaperApi: () => ctx.api }));
vi.mock("../src/live/learning/students/api", () => ({ useStudentLearningApi: () => ctx.api }));
vi.mock("../src/live/roster/api", () => ({ useRosterApi: () => ctx.roster }));

import { useTaskList } from "../src/live/tasks/list-flow";
import { usePaperList } from "../src/live/papers/list-flow";
import { useLearningTaskList } from "../src/live/learning/list-flow";
import { useStudentList } from "../src/live/learning/students/list-flow";
import { clearLearningMemory, learningIdentity } from "../src/live/learning/memory";

const taught = (grades: number[]) => ({
  items: grades.map((gradeLevel, index) => ({
    id: uuid(40 + index),
    name: `${gradeLevel}01`,
    schoolYear: "2026-2027",
    gradeLevel,
    classNumber: 1,
    managedBy: uuid(1),
    status: "active",
    studentCount: 1,
    eligibleStudentCount: 1,
    updatedAt: "2026-12-01T00:00:00Z",
    allowedActions: ["read"],
  })),
  total: grades.length,
  page: 1,
  pageSize: 100,
});

let scope: EffectScope;
const flush = async () => { for (let i = 0; i < 10; i++) { await Promise.resolve(); await nextTick(); } };

beforeEach(() => {
  vi.spyOn(console, "warn").mockImplementation(() => {});
  clearLearningMemory();
  learningIdentity(`${uuid(1)}:teacher`);
  scope = effectScope();
  ctx.session = reactive({
    principalKey: `${uuid(1)}:teacher`,
    user: { id: uuid(1), role: "teacher" },
    checking: false,
    error: "",
    scopeEpoch: 1,
    workspaceEpoch: 1,
  });
  ctx.replace.mockReset().mockImplementation(async ({ query }) => { ctx.route.query = query; ctx.route.fullPath = `/?${new URLSearchParams(query)}`; });
});
afterEach(() => { scope.stop(); vi.restoreAllMocks(); });

it("试卷任务首次进入默认开放中和唯一任教年级，清空后写入全部状态与全部年级", async () => {
  ctx.route = reactive({ query: {}, fullPath: "/live/teacher/tasks" });
  ctx.roster = { listClasses: vi.fn().mockResolvedValue(taught([5])) };
  ctx.api = { list: vi.fn().mockResolvedValue({ serverNow: "2026-11-11T01:00:00Z", items: [], page: 1, pageSize: 20, total: 0 }) };
  const flow = scope.run(useTaskList)!;
  await flush();
  expect(ctx.route.query).toMatchObject({ status: "active", gradeLevel: "5" });
  expect(ctx.api.list.mock.calls[0]![0]).toMatchObject({ status: "active", gradeLevel: 5 });
  flow.form.status = "";
  flow.form.gradeChoice = "";
  await flow.search();
  await flush();
  expect(ctx.route.query).toMatchObject({ status: "all", gradeScope: "all" });
});

it("试卷任务多年级默认任教年级，管理员无任教时回退全部年级", async () => {
  ctx.route = reactive({ query: {}, fullPath: "/live/teacher/tasks" });
  ctx.roster = { listClasses: vi.fn().mockResolvedValue(taught([5, 6])) };
  ctx.api = { list: vi.fn().mockResolvedValue({ serverNow: "2026-11-11T01:00:00Z", items: [], page: 1, pageSize: 20, total: 0 }) };
  scope.run(useTaskList);
  await flush();
  expect(ctx.route.query).toMatchObject({ status: "active", gradeScope: "teaching" });
  scope.stop();
  scope = effectScope();
  ctx.route = reactive({ query: {}, fullPath: "/live/teacher/tasks" });
  ctx.roster = { listClasses: vi.fn().mockResolvedValue(taught([])) };
  scope.run(useTaskList);
  await flush();
  expect(ctx.route.query).toMatchObject({ status: "active", gradeScope: "all" });
});

it("我的试卷与学情列表首次进入套用任教年级，地址写明全部后刷新保持", async () => {
  ctx.roster = { listClasses: vi.fn().mockResolvedValue(taught([5])) };
  ctx.api = {
    list: vi.fn().mockImplementation(async (filters: { page: number; pageSize: number }) => ({
      items: [],
      groups: [],
      classes: [],
      subjects: [],
      subject: null,
      page: filters.page,
      pageSize: filters.pageSize,
      total: 0,
      asOf: "2026-11-11T01:00:00Z",
      serverNow: "2026-11-11T01:00:00Z",
    })),
  };
  ctx.route = reactive({ query: {}, fullPath: "/live/teacher/papers" });
  scope.run(usePaperList);
  await flush();
  expect(ctx.route.query).toMatchObject({ gradeLevel: "5" });
  scope.stop();
  scope = effectScope();
  ctx.route = reactive({ query: { gradeScope: "all" }, fullPath: "/live/teacher/papers?gradeScope=all" });
  scope.run(usePaperList);
  await flush();
  expect(ctx.route.query).toEqual({ gradeScope: "all" });

  scope.stop();
  scope = effectScope();
  ctx.route = reactive({ query: {}, fullPath: "/live/teacher/learning/tasks" });
  scope.run(useLearningTaskList);
  await flush();
  expect(ctx.route.query).toMatchObject({ gradeLevel: "5" });
  expect(ctx.route.query.status).toBeUndefined();

  scope.stop();
  scope = effectScope();
  ctx.route = reactive({ query: {}, fullPath: "/live/teacher/learning/students" });
  scope.run(useStudentList);
  await flush();
  expect(ctx.route.query).toMatchObject({ gradeLevel: "5" });
});

it("新建试卷时读取唯一任教年级，多年级则不预填", async () => {
  ctx.roster = { listClasses: vi.fn().mockResolvedValue(taught([5])) };
  ctx.api = { list: vi.fn().mockResolvedValue({ items: [], page: 1, pageSize: 20, total: 0 }) };
  ctx.route = reactive({ query: { gradeScope: "all" }, fullPath: "/live/teacher/papers?gradeScope=all" });
  const single = scope.run(usePaperList)!;
  await flush();
  await single.openCreate();
  expect(single.taughtGrades.value).toEqual([5]);
  expect(single.createOpen.value).toBe(true);

  scope.stop();
  scope = effectScope();
  ctx.roster = { listClasses: vi.fn().mockResolvedValue(taught([5, 6])) };
  ctx.route = reactive({ query: { gradeScope: "all" }, fullPath: "/live/teacher/papers?gradeScope=all" });
  const multi = scope.run(usePaperList)!;
  await flush();
  await multi.openCreate();
  expect(multi.taughtGrades.value).toEqual([5, 6]);
});
