import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { effectScope, nextTick, reactive, type EffectScope } from "vue";
import { LiveApiError } from "../src/live/http";
import { clearLearningMemory, learningIdentity, learningListTarget } from "../src/live/learning/memory";
import type { TaskFilters, TaskSummary } from "../src/live/tasks/types";
import { body, task, time, uuid } from "./task-support";

const ctx = vi.hoisted(() => ({ route: {} as any, session: {} as any, api: {} as any, roster: {} as any, replace: vi.fn() }));
vi.mock("vue-router", () => ({ useRoute: () => ctx.route, useRouter: () => ({ replace: ctx.replace }) }));
vi.mock("../src/live/session", () => ({ useLiveSession: () => ctx.session }));
vi.mock("../src/live/tasks/api", () => ({ useTaskApi: () => ctx.api }));
vi.mock("../src/live/roster/api", () => ({ useRosterApi: () => ctx.roster }));
import { useLearningTaskList } from "../src/live/learning/list-flow";

const owner = `${uuid(1)}:teacher`;
let scope: EffectScope;
const flush = async () => { for (let i = 0; i < 8; i++) { await Promise.resolve(); await nextTick(); } };
const groupTask = (classId = uuid(30), id = uuid(20)) => task({ ...body(), requestId: id, classIds: [classId] });
const packet = (filters: TaskFilters, items: TaskSummary[] = [groupTask()], total = items.length) => ({ serverNow: time, items, total, page: filters.page, pageSize: filters.pageSize });
function deferred<T>() { let resolve!: (value: T) => void; const promise = new Promise<T>(done => { resolve = done; }); return { promise, resolve }; }
beforeEach(() => {
  vi.spyOn(console, "warn").mockImplementation(() => {}); clearLearningMemory(); learningIdentity(owner); scope = effectScope();
  ctx.route = reactive({ query: {}, fullPath: "/live/teacher/learning/tasks" });
  ctx.session = reactive({ principalKey: owner, user: { id: uuid(1), role: "teacher" }, checking: false, error: "", scopeEpoch: 1 });
  ctx.roster = { listClasses: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 100 }) };
  ctx.replace.mockReset().mockImplementation(async ({ query }) => { ctx.route.query = query; });
  ctx.api = { list: vi.fn(async (filters: TaskFilters) => packet(filters)) };
});
afterEach(() => { scope.stop(); vi.restoreAllMocks(); });
async function ready(query: object = {}) { ctx.route.query = query; const f = scope.run(useLearningTaskList)!; await flush(); return f; }

describe("真实学情入口复用任务读取及应用范围", () => {
  it("只读取任务列表，两个入口使用任务编号，带已应用班级，不使用尚未查询表单", async () => {
    const first = task({ ...body(), classIds: [uuid(30), uuid(31)] }), second = { ...first, taskId: uuid(21) };
    ctx.api.list.mockImplementation(async (filters: TaskFilters) => packet(filters, [first, second]));
    const f = await ready({ classId: uuid(30) });
    expect(ctx.api.list).toHaveBeenCalledTimes(1); expect(ctx.api.list.mock.calls[0]![0]).toMatchObject({ page: 1, pageSize: 20, classId: uuid(30) });
    f.form.classId = uuid(31);
    expect(f.analysisTarget(first)).toEqual({ path: `/live/teacher/tasks/${first.taskId}/analysis`, query: { classId: uuid(30), returnTo: "/live/teacher/learning/tasks" } });
    expect(f.analysisTarget(second).path).toContain(uuid(21));
    expect(first.paperId).toBe(second.paperId); expect(f.data.value!.items[0]!.progress.expected).toBe(4);
    expect(learningListTarget(owner).query.classId).toBe(uuid(30));
  });
  it("没有提交或已结束任务仍可选择分析，状态不改变入口", async () => {
    const closed = { ...groupTask(), status: "closed" as const, availability: "closed" as const, closedAt: time };
    ctx.api.list.mockImplementation(async (filters: TaskFilters) => packet(filters, [closed]));
    const f = await ready(); expect(f.data.value!.items[0]!.progress.submitted).toBe(0);
    expect(f.analysisTarget(closed)).toEqual({ path: `/live/teacher/tasks/${closed.taskId}/analysis`, query: { returnTo: "/live/teacher/learning/tasks" } });
  });
  it("相同范围刷新失败保留上次结果与未查询表单，新范围失败清空旧结果", async () => {
    const f = await ready(); const original = f.data.value;
    f.form.keyword = "未查询内容"; ctx.api.list.mockRejectedValue(new LiveApiError(503, "DEPENDENCY_UNAVAILABLE", "离线"));
    await f.load(); expect(f.data.value).toBe(original); expect(f.form.keyword).toBe("未查询内容"); expect(f.error.value).toContain("服务暂时不可用");
    ctx.route.query = { keyword: "新范围" }; await flush(); expect(f.data.value).toBeNull();
    expect(learningListTarget(owner).query).not.toHaveProperty("keyword");
  });
  it("搜索和分页使用网址，返回选择页只记已应用查询而非表单草稿", async () => {
    ctx.api.list.mockImplementation(async (filters: TaskFilters) => packet(filters, [groupTask()], 200));
    const f = await ready(); f.form.keyword = "科学周练"; f.form.schoolYear = "2026-2027";
    await f.search(); await flush(); await f.page(2, 50); await flush();
    expect(ctx.route.query).toMatchObject({ keyword: "科学周练", schoolYear: "2026-2027", page: "2", pageSize: "50" });
    f.form.keyword = "还没查询";
    expect(learningListTarget(owner).query).toMatchObject({ keyword: "科学周练", page: "2", pageSize: "50" });
    expect(f.form.keyword).toBe("还没查询");
  });
  it("无效学年和发布时间拒绝查询，不默默忽略条件", async () => {
    const f = await ready(), reads = ctx.api.list.mock.calls.length; ctx.replace.mockClear();
    f.form.schoolYear = "2026-2029"; await f.search(); expect(f.error.value).toContain("连续");
    f.form.schoolYear = ""; f.form.from = "invalid"; await f.search(); expect(f.error.value).toContain("有效");
    f.form.from = "2026-11-11T01:00:00Z"; f.form.to = "2026-11-11T00:00:00Z"; await f.search(); expect(f.error.value).toContain("晚于");
    expect(ctx.replace).not.toHaveBeenCalled(); expect(ctx.api.list).toHaveBeenCalledTimes(reads);
  });
  it("重复查询相同条件会主动重读而非等待网址变化", async () => {
    const f = await ready(); await f.search(); expect(ctx.api.list).toHaveBeenCalledTimes(2);
  });
  it("超出末页时归正并记忆最终页，不使用空页覆盖有效选择位置", async () => {
    ctx.api.list.mockImplementation(async (filters: TaskFilters) => packet(filters, filters.page > 2 ? [] : [groupTask()], 21));
    const f = await ready({ page: "3" });
    expect(ctx.route.query.page).toBe("2"); expect(f.data.value!.page).toBe(2); expect(learningListTarget(owner).query.page).toBe("2");
  });
  it("服务端返回其他班级任务时拒绝展示或生成错误范围入口", async () => {
    const f = await ready({ classId: uuid(31) });
    expect(f.data.value).toBeNull(); expect(f.error.value).toContain("任务响应不完整"); expect(learningListTarget(owner).query).toEqual({});
  });
});

describe("学情选择页读取、身份与内存恢复", () => {
  it("快速切班迟到响应不能覆盖新班，也不能覆盖返回查询记忆", async () => {
    const waiting = deferred<ReturnType<typeof packet>>();
    ctx.api.list.mockImplementationOnce(() => waiting.promise).mockImplementation(async (filters: TaskFilters) => packet(filters, [groupTask(uuid(31), uuid(21))]));
    const f = await ready({ classId: uuid(30) }); ctx.route.query = { classId: uuid(31) }; await flush();
    expect(f.data.value!.items[0]!.taskId).toBe(uuid(21));
    waiting.resolve(packet({ page: 1, pageSize: 20, keyword: "", classId: uuid(30) })); await flush();
    expect(f.data.value!.items[0]!.taskId).toBe(uuid(21)); expect(learningListTarget(owner).query.classId).toBe(uuid(31));
  });
  it("同人核验保留列表和未查询输入，核验完成后重新读取", async () => {
    const f = await ready(), original = f.data.value, reads = ctx.api.list.mock.calls.length;
    f.form.keyword = "保留输入"; ctx.session.checking = true; ctx.session.user = null; ctx.session.scopeEpoch++;
    await flush(); expect(f.data.value).toBe(original); expect(ctx.api.list).toHaveBeenCalledTimes(reads);
    ctx.session.user = { id: uuid(1), role: "teacher" }; ctx.session.checking = false;
    await flush(); expect(ctx.api.list).toHaveBeenCalledTimes(reads + 1); expect(f.form.keyword).toBe("保留输入"); expect(learningListTarget(owner).query).not.toHaveProperty("keyword");
  });
  it("核验期间旧请求完成也不会成为新确认的数据", async () => {
    const waiting = deferred<ReturnType<typeof packet>>(); ctx.api.list.mockImplementationOnce(() => waiting.promise);
    const f = await ready(); ctx.session.checking = true; ctx.session.scopeEpoch++; await flush();
    waiting.resolve(packet({ page: 1, pageSize: 20, keyword: "" })); await flush(); expect(f.data.value).toBeNull();
    ctx.session.checking = false; await flush(); expect(f.data.value!.items[0]!.taskId).toBe(uuid(20));
  });
  it("换人清除列表和查询记忆，迟到响应不能写入新身份", async () => {
    const waiting = deferred<ReturnType<typeof packet>>(); ctx.api.list.mockImplementationOnce(() => waiting.promise);
    const f = await ready({ keyword: "本人查询" });
    const other = `${uuid(2)}:teacher`; learningIdentity(other); ctx.session.principalKey = other; ctx.session.user = { id: uuid(2), role: "teacher" }; await flush();
    waiting.resolve(packet({ page: 1, pageSize: 20, keyword: "本人查询" })); await flush();
    expect(f.data.value).toBeNull(); expect(learningListTarget(owner).query).toEqual({}); expect(learningListTarget(other).query).toEqual({});
  });
  it("销毁页面时取消旧读取，完成回调不恢复列表或记忆", async () => {
    const waiting = deferred<ReturnType<typeof packet>>(); ctx.api.list.mockImplementationOnce(() => waiting.promise);
    const f = await ready(); scope.stop(); waiting.resolve(packet({ page: 1, pageSize: 20, keyword: "" })); await flush();
    expect(f.data.value).toBeNull(); expect(learningListTarget(owner).query).toEqual({});
  });
});
