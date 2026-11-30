import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { effectScope, nextTick, reactive, type EffectScope } from "vue";
import { LiveApiError } from "../src/live/http";
const ctx = vi.hoisted(() => ({ api: {} as any, session: {} as any, route: {} as any, replace: vi.fn() }));
vi.mock("../src/live/session", () => ({ useLiveSession: () => ctx.session }));
vi.mock("../src/live/question-imports/api", () => ({ useQuestionImportJobsApi: () => ctx.api }));
vi.mock("vue-router", () => ({ useRoute: () => ctx.route, useRouter: () => ({ replace: ctx.replace }) }));
import { useImportJob, useImportJobList } from "../src/live/question-imports/flow";
import { importJobStatusLabel, type ImportJobStatus } from "../src/live/question-imports/types";
const id = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const job = (n = 1, status: ImportJobStatus = "completed", matchingAvailable = true) => ({ id: id(n), status, questionCount: 1, items: [], matchingAvailable });
function deferred<T>() { let resolve!: (v: T) => void; const promise = new Promise<T>((yes) => { resolve = yes; }); return { promise, resolve }; }
let scope: EffectScope;
beforeEach(() => {
  vi.useFakeTimers(); vi.spyOn(console, "warn").mockImplementation(() => {});
  ctx.session = reactive({ user: { id: id(10), role: "teacher" }, principalKey: `${id(10)}:teacher`, workspaceEpoch: 1, scopeEpoch: 1, checking: false, error: "" });
  ctx.route = reactive({ params: { jobId: id(1) }, query: {} });
  ctx.api = { get: vi.fn().mockResolvedValue(job()), list: vi.fn().mockResolvedValue({ items: [job()], page: 1, pageSize: 20, total: 1 }), run: vi.fn().mockResolvedValue({ job: job(1, "queued"), replayed: false }) };
  ctx.replace.mockReset(); scope = effectScope();
});
afterEach(() => { scope.stop(); vi.clearAllTimers(); vi.useRealTimers(); vi.restoreAllMocks(); });
async function flush() { await nextTick(); await Promise.resolve(); await nextTick(); }
describe("批次读取与主动匹配流程", () => {
  it("只轮询进行中的批次，失败停止轮询，重试由教师主动发起", async () => {
    ctx.api.get.mockResolvedValueOnce(job(1, "running")).mockRejectedValueOnce(new Error("offline"));
    const flow = scope.run(() => useImportJob())!; await flush(); expect(flow.job.value?.status).toBe("running");
    await vi.advanceTimersByTimeAsync(2500); expect(flow.error.value).toContain("offline");
    await vi.advanceTimersByTimeAsync(10000); expect(ctx.api.get).toHaveBeenCalledTimes(2);
    await flow.load(); expect(flow.job.value?.status).toBe("completed");
  });
  it("暂停批次不轮询，手动读取恢复后静默更新，服务再停时保留原批次", async () => {
    ctx.api.get.mockResolvedValueOnce(job(1, "queued", false));
    const flow = scope.run(() => useImportJob())!;
    await flush();
    await vi.advanceTimersByTimeAsync(10000);
    expect(ctx.api.get).toHaveBeenCalledTimes(1);

    ctx.api.get.mockResolvedValueOnce(job(1, "running"));
    await flow.load();
    const pending = deferred<ReturnType<typeof job>>();
    ctx.api.get.mockReturnValueOnce(pending.promise);
    await vi.advanceTimersByTimeAsync(2500);
    expect(ctx.api.get).toHaveBeenCalledTimes(3);
    expect(flow.loading.value).toBe(false);
    expect(flow.busy.value).toBe(false);
    expect(flow.job.value?.status).toBe("running");

    pending.resolve(job(1, "running", false));
    await flush();
    expect(flow.job.value?.matchingAvailable).toBe(false);
    await vi.advanceTimersByTimeAsync(10000);
    expect(ctx.api.get).toHaveBeenCalledTimes(3);
  });
  it("供应商冷却时以 12 秒静默探测，普通待匹配批次继续原轮询间隔", async () => {
    const cooling = { ...job(1, "running"), error: { code: "MATCHING_PROVIDER_COOLDOWN", message: "供应商正在恢复" } };
    const unavailable = { ...cooling, ...job(2, "queued", false) };
    const page = (items: ReturnType<typeof job>[]) => ({ items, page: 1, pageSize: 20, total: items.length });
    expect(importJobStatusLabel(cooling)).toBe("等待 AI 恢复");
    expect(importJobStatusLabel(unavailable)).toBe("匹配暂停");
    expect(importJobStatusLabel({ ...cooling, status: "failed" })).toBe("匹配失败");

    ctx.api.get.mockResolvedValueOnce(cooling);
    ctx.api.list.mockResolvedValueOnce(page([cooling, unavailable]));
    const detail = scope.run(() => useImportJob())!;
    const list = scope.run(() => useImportJobList())!;
    await flush();

    const detailRead = deferred<ReturnType<typeof job>>();
    const listRead = deferred<ReturnType<typeof page>>();
    ctx.api.get.mockReturnValueOnce(detailRead.promise);
    ctx.api.list.mockReturnValueOnce(listRead.promise);
    await vi.advanceTimersByTimeAsync(11_999);
    expect(ctx.api.get).toHaveBeenCalledTimes(1);
    expect(ctx.api.list).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(1);
    expect(ctx.api.get).toHaveBeenCalledTimes(2);
    expect(ctx.api.list).toHaveBeenCalledTimes(2);
    expect(detail.loading.value).toBe(false);
    expect(list.loading.value).toBe(false);
    expect(detail.job.value?.error).toEqual(cooling.error);

    detailRead.resolve(job(1, "running"));
    listRead.resolve(page([cooling, job(3, "queued")]));
    await flush();
    await vi.advanceTimersByTimeAsync(2500);
    expect(ctx.api.get).toHaveBeenCalledTimes(3);
    expect(ctx.api.list).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(500);
    expect(ctx.api.list).toHaveBeenCalledTimes(3);
  });
  it("同用户核验不丢批次；确认换人清空，迟到响应不回填", async () => {
    const flow = scope.run(() => useImportJob())!; await flush();
    ctx.session.checking = true; ctx.session.user = null; ctx.session.scopeEpoch++; await flush(); expect(flow.job.value?.id).toBe(id(1)); expect(flow.paused.value).toBe(true);
    ctx.session.checking = false; ctx.session.user = { id: id(10), role: "teacher" }; ctx.session.scopeEpoch++; await flush();
    const pending = deferred<any>(); ctx.api.get.mockReturnValue(pending.promise); const read = flow.load();
    ctx.session.principalKey = `${id(20)}:teacher`; ctx.session.workspaceEpoch++; ctx.session.user = null; await flush(); expect(flow.job.value).toBeNull();
    pending.resolve(job()); await read; expect(flow.job.value).toBeNull();
  });
  it("重匹配未知结果不自动重发，主动重试沿用原请求编号与原题集合", async () => {
    const flow = scope.run(() => useImportJob())!; await flush();
    ctx.api.run.mockRejectedValueOnce(new LiveApiError(503, "DEPENDENCY_UNAVAILABLE", "lost"));
    await flow.run("rematch", ["q1"]); expect(flow.pendingRun.value).not.toBeNull(); const request = flow.pendingRun.value;
    await flow.run("retry_failed"); expect(ctx.api.run).toHaveBeenCalledTimes(1);
    ctx.api.run.mockResolvedValueOnce({ job: job(), replayed: true }); await flow.run("rematch", ["q1"], true);
    expect(ctx.api.run.mock.calls[1]).toEqual([id(1), request!.requestId, "rematch", ["q1"]]); expect(flow.pendingRun.value).toBeNull();
  });
  it("AI 未配置的明确拒绝可手动重新读取，无需按未知结果重放", async () => {
    const flow = scope.run(() => useImportJob())!;
    await flush();
    ctx.api.run.mockRejectedValueOnce(new LiveApiError(503, "MATCHING_NOT_CONFIGURED", "AI 服务尚未配置"));
    await flow.run("rematch", ["q1"]);
    expect(flow.pendingRun.value).toBeNull();
    expect(flow.job.value?.matchingAvailable).toBe(false);
    expect(flow.error.value).toBeTruthy();
    expect(ctx.api.get).toHaveBeenCalledTimes(1);
    await flow.load();
    expect(flow.job.value?.matchingAvailable).toBe(true);
    expect(flow.error.value).toBe("");
  });
  it("切换到另一批次时，旧匹配响应不能替换当前批次", async () => {
    const flow = scope.run(() => useImportJob())!; await flush(); const pending = deferred<any>(); ctx.api.run.mockReturnValue(pending.promise);
    const write = flow.run("rematch", ["q1"]); ctx.api.get.mockResolvedValue(job(2)); ctx.route.params.jobId = id(2); await flush();
    pending.resolve({ job: job(1), replayed: false }); await write; expect(flow.job.value?.id).toBe(id(2));
  });
  it("批次筛选和页码落在网址，身份变化清除旧列表", async () => {
    ctx.route.query = { page: "2", pageSize: "50", bookId: id(3), status: "failed" };
    const flow = scope.run(() => useImportJobList())!; await flush(); expect(ctx.api.list.mock.calls[0][0]).toEqual({ page: 2, pageSize: 50, bookId: id(3), status: "failed" });
    await flow.search(id(4), "completed", 1); expect(ctx.replace).toHaveBeenCalledWith({ query: { bookId: id(4), status: "completed", page: "1", pageSize: "50" } });
    ctx.session.principalKey = null; ctx.session.workspaceEpoch++; ctx.session.user = null; await flush(); expect(flow.data.value).toBeNull();
  });
  it("批次列表的查询可按原筛选重读；后台更新不触发表格加载", async () => {
    const page = (available: boolean) => ({ items: [job(1, "queued", available)], page: 1, pageSize: 20, total: 1 });
    ctx.api.list.mockResolvedValueOnce(page(false));
    const flow = scope.run(() => useImportJobList())!;
    await flush();
    await vi.advanceTimersByTimeAsync(10000);
    expect(ctx.api.list).toHaveBeenCalledTimes(1);

    ctx.api.list.mockResolvedValueOnce(page(true));
    await flow.search();
    expect(ctx.replace).not.toHaveBeenCalled();
    const pending = deferred<ReturnType<typeof page>>();
    ctx.api.list.mockReturnValueOnce(pending.promise);
    await vi.advanceTimersByTimeAsync(3000);
    expect(ctx.api.list).toHaveBeenCalledTimes(3);
    expect(flow.loading.value).toBe(false);
    expect(flow.data.value?.items[0]?.matchingAvailable).toBe(true);
    pending.resolve(page(false));
    await flush();
    expect(flow.data.value?.items[0]?.matchingAvailable).toBe(false);
    await vi.advanceTimersByTimeAsync(10000);
    expect(ctx.api.list).toHaveBeenCalledTimes(3);
  });
});
