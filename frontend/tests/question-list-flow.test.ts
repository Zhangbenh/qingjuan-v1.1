import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { effectScope, nextTick, reactive, type EffectScope } from "vue";
import type { QuestionPage } from "../src/live/questions/types";

const ctx = vi.hoisted(() => ({ route: {} as any, session: {} as any, api: {} as any, replace: vi.fn(), push: vi.fn() }));
vi.mock("vue-router", () => ({ useRoute: () => ctx.route, useRouter: () => ({ replace: ctx.replace, push: ctx.push }) }));
vi.mock("element-plus", () => ({ ElMessageBox: { confirm: vi.fn() } }));
vi.mock("../src/live/session", () => ({ useLiveSession: () => ctx.session }));
vi.mock("../src/live/questions/api", () => ({ useQuestionApi: () => ctx.api }));
import { useQuestionList } from "../src/live/questions/list-flow";

const uuid = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
function result(page = 1, total = 38): QuestionPage {
  return { page, pageSize: 20, total, items: Array.from({ length: Math.max(0, Math.min(20, total - (page - 1) * 20)) }, (_, i) => ({ id: uuid((page - 1) * 20 + i + 1), questionType: "single", subject: "科学", stemPreview: `题目${(page - 1) * 20 + i + 1}`, knowledgeTags: [], defaultScore: 2, status: "active", updatedAt: "2026-11-11T00:00:00.000001Z", allowedActions: ["read"] })) };
}
function deferred<T>() { let resolve!: (value: T) => void, reject!: (error: Error) => void; const promise = new Promise<T>((yes, no) => { resolve = yes; reject = no; }); return { promise, resolve, reject }; }
let scope: EffectScope;
beforeEach(() => {
  vi.spyOn(console, "warn").mockImplementation(() => {});
  ctx.route = reactive({ query: { page: "1", pageSize: "20" } as Record<string, string>, fullPath: "/live/teacher/questions?page=1&pageSize=20" });
  ctx.session = reactive({ user: { id: "teacher-a" }, scopeEpoch: 1, checking: false, error: "" });
  ctx.api = { list: vi.fn().mockResolvedValue(result()), get: vi.fn().mockResolvedValue(null) };
  ctx.replace.mockReset().mockImplementation(async (target) => { ctx.route.query = target.query; ctx.route.fullPath = `/live/teacher/questions?${new URLSearchParams(target.query)}`; });
  ctx.push.mockReset(); scope = effectScope();
});
afterEach(() => { scope.stop(); vi.restoreAllMocks(); });
async function flush() { await Promise.resolve(); await nextTick(); await Promise.resolve(); await nextTick(); }
function use() { return scope.run(useQuestionList)!; }

describe("真实题库分页状态", () => {
  it("加载第2页时保留已确认总数，不能把38题临时变成0题", async () => {
    const flow = use(); await flush(); expect(flow.paginationTotal.value).toBe(38);
    const pending = deferred<QuestionPage>(); ctx.api.list.mockReturnValueOnce(pending.promise);
    await flow.page(2); await flush();
    expect(flow.filters.value.page).toBe(2); expect(flow.loading.value).toBe(true);
    expect(flow.data.value).toBeNull(); expect(flow.paginationTotal.value).toBe(38);
    pending.resolve(result(2)); await flush();
    expect(flow.data.value?.items).toHaveLength(18); expect(flow.filters.value.page).toBe(2);
    expect(ctx.replace).toHaveBeenCalledTimes(1);
  });

  it("刷新第2页时总数未知，不能先向分页控件报0再修正", async () => {
    ctx.route.query.page = "2"; const pending = deferred<QuestionPage>(); ctx.api.list.mockReturnValueOnce(pending.promise);
    const flow = use(); expect(flow.paginationTotal.value).toBeNull(); expect(flow.filters.value.page).toBe(2);
    pending.resolve(result(2)); await flush();
    expect(flow.paginationTotal.value).toBe(38); expect(flow.data.value?.items).toHaveLength(18);
    expect(ctx.replace).not.toHaveBeenCalled();
  });

  it("旧分页请求迟到不覆盖最新页的题目和总数", async () => {
    const flow = use(); await flush();
    const old = deferred<QuestionPage>(); ctx.api.list.mockReturnValueOnce(old.promise);
    await flow.page(2); await flush();
    const oldSignal = ctx.api.list.mock.calls.at(-1)![1] as AbortSignal;
    ctx.api.list.mockResolvedValueOnce(result(1, 7)); await flow.page(1); await flush();
    old.resolve(result(2)); await flush();
    expect(oldSignal.aborted).toBe(true); expect(flow.filters.value.page).toBe(1);
    expect(flow.paginationTotal.value).toBe(7); expect(flow.data.value?.items).toHaveLength(7);
  });

  it("身份变化立即清除旧题和统计，旧教师的迟到响应不得回填", async () => {
    const flow = use(); await flush();
    const old = deferred<QuestionPage>(); ctx.api.list.mockReturnValueOnce(old.promise); await flow.page(2); await flush();
    const fresh = deferred<QuestionPage>(); ctx.api.list.mockReturnValueOnce(fresh.promise);
    ctx.session.user = { id: "teacher-b" }; ctx.session.scopeEpoch++;
    expect(flow.paginationTotal.value).toBeNull(); expect(flow.data.value).toBeNull(); await flush();
    old.resolve(result(2)); await flush(); expect(flow.paginationTotal.value).toBeNull(); expect(flow.data.value).toBeNull();
    fresh.resolve(result(2, 25)); await flush(); expect(flow.paginationTotal.value).toBe(25); expect(flow.data.value?.items).toHaveLength(5);
  });

  it("列表失败与重试期间保留总数，不改变网址页码", async () => {
    const flow = use(); await flush(); ctx.api.list.mockRejectedValueOnce(new Error("unavailable"));
    await flow.page(2); await flush(); expect(flow.error.value).not.toBe(""); expect(flow.paginationTotal.value).toBe(38);
    ctx.api.list.mockResolvedValueOnce(result(2)); await flow.load();
    expect(flow.filters.value.page).toBe(2); expect(flow.error.value).toBe(""); expect(flow.data.value?.items).toHaveLength(18);
  });

  it("服务器确认没有结果时将越界页收回第1页，不能循环重载", async () => {
    ctx.route.query.page = "99"; ctx.api.list.mockResolvedValue(result(1, 0)); const flow = use(); await flush(); await flush();
    expect(flow.paginationTotal.value).toBe(0); expect(flow.filters.value.page).toBe(1);
    expect(ctx.replace).toHaveBeenCalledTimes(1); expect(ctx.api.list).toHaveBeenCalledTimes(2);
  });

  it("每页数量变化回第1页；预览切换不重新读取题库", async () => {
    const flow = use(); await flush(); await flow.openPreview(uuid(1)); await flush();
    expect(ctx.api.list).toHaveBeenCalledTimes(1); expect(ctx.api.get).toHaveBeenCalledTimes(1);
    await flow.page(1, 50); await flush();
    expect(flow.filters.value.pageSize).toBe(50); expect(flow.filters.value.page).toBe(1);
    expect(ctx.route.query.previewId).toBe(uuid(1));
  });
});
