import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { effectScope, nextTick, reactive, type EffectScope } from "vue";
import { LiveApiError } from "../src/live/http";
const ctx = vi.hoisted(() => ({ session: {} as any, api: {} as any, route: {} as any, router: {} as any, knowledge: {} as any, validate: vi.fn(), leaveGuard: null as null | (() => boolean) }));
vi.mock("../src/live/session", () => ({ useLiveSession: () => ctx.session }));
vi.mock("../src/live/recognitions/api", () => ({ useRecognitionApi: () => ctx.api }));
vi.mock("../src/live/knowledge/api", () => ({ useKnowledgeApi: () => ctx.knowledge }));
vi.mock("../src/live/recognitions/model", () => ({ validateRecognitionImages: ctx.validate }));
vi.mock("vue-router", () => ({ useRoute: () => ctx.route, useRouter: () => ctx.router, onBeforeRouteLeave: (guard: () => boolean) => { ctx.leaveGuard = guard; } }));
import { useRecognitionWorkspace } from "../src/live/recognitions/flow";
const id = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const time = "2026-11-12T00:00:00.000001Z";
const job = () => ({ id: id(1), requestId: id(2), subject: "科学", bookId: id(3), status: "completed", totalImages: 1, succeededImages: 1, failedImages: 0, discardedImages: 0, draftCount: 1, activeCount: 0, createdAt: time, updatedAt: time, runId: id(4), runKind: "recognize", items: [], service: { configured: true, model: "fixture" } });
function deferred<T>() { let resolve!: (v: T) => void, reject!: (reason: unknown) => void; const promise = new Promise<T>((r, j) => { resolve = r; reject = j; }); return { promise, resolve, reject }; }
let scope: EffectScope, storage: Map<string, string>;
beforeEach(() => {
  vi.spyOn(console, "warn").mockImplementation(() => {}); scope = effectScope(); storage = new Map();
  ctx.validate.mockReset().mockResolvedValue(undefined);
  vi.stubGlobal("sessionStorage", { getItem: (k: string) => storage.get(k) ?? null, setItem: (k: string, v: string) => { storage.set(k, v); }, removeItem: (k: string) => { storage.delete(k); } });
  ctx.session = reactive({ user: { id: id(10), role: "teacher" }, principalKey: `${id(10)}:teacher`, scopeEpoch: 1, checking: false, error: "" });
  ctx.route = reactive({ params: {}, query: {} }); ctx.router = { push: vi.fn().mockResolvedValue(undefined), replace: vi.fn().mockResolvedValue(undefined) };
  ctx.api = { list: vi.fn().mockResolvedValue({ items: [], page: 1, pageSize: 20, total: 0, service: { configured: true, model: "fixture" } }), get: vi.fn().mockResolvedValue(job()), create: vi.fn().mockResolvedValue(job()), run: vi.fn().mockResolvedValue(job()) };
  ctx.knowledge = { list: vi.fn().mockResolvedValue({ items: [{ id: id(3), nodeType: "book", effectiveActive: true, subject: "科学", name: "五上" }] }) };
});
afterEach(() => { scope.stop(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });
async function flush() { await nextTick(); await Promise.resolve(); await Promise.resolve(); }
async function setup(detail = false) { if (detail) ctx.route.params.recognitionId = id(1); const f = scope.run(() => useRecognitionWorkspace())!; await flush(); if (!detail) { f.bookId.value = id(3); await f.select([new File(["image"], "原图.png", { type: "image/png" })]); } return f; }
describe("识别任务前端流程", () => {
  it("选择图片不发识别，明确提交一次后打开任务，客户端不生成正式题目", async () => { const f = await setup(); expect(ctx.api.create).not.toHaveBeenCalled(); await f.create(); expect(ctx.api.create).toHaveBeenCalledTimes(1); expect(ctx.router.push).toHaveBeenCalledWith(`/live/teacher/questions/recognitions/${id(1)}`); expect(f.files.value).toHaveLength(0); expect(storage.size).toBe(0); });
  it("双击不重复提交，来源File在成功前保留", async () => { const f = await setup(); const pending = deferred<any>(); ctx.api.create.mockReturnValue(pending.promise); const first = f.create(); await f.create(); expect(ctx.api.create).toHaveBeenCalledTimes(1); expect(f.files.value).toHaveLength(1); pending.resolve(job()); await first; });
  it("处理中阻止外部离开，但成功后允许自己的任务详情导航", async () => { const f = await setup(); const pending = deferred<any>(); ctx.api.create.mockReturnValue(pending.promise); const first = f.create(); expect(ctx.leaveGuard?.()).toBe(false); ctx.router.push.mockImplementation(async () => { expect(f.submitting.value).toBe(true); expect(ctx.leaveGuard?.()).toBe(true); }); pending.resolve(job()); await first; expect(f.error.value).toBe(""); });
  it("创建成功后导航失败仍保留原请求，只通过查询恢复", async () => { const f = await setup(); ctx.router.push.mockRejectedValueOnce(new Error("navigation interrupted")); await f.create(); expect(f.pendingId.value).not.toBe(""); expect(f.files.value).toHaveLength(1); ctx.api.list.mockResolvedValueOnce({ items: [job()] }); await f.checkPending(); expect(ctx.api.create).toHaveBeenCalledTimes(1); expect(f.pendingId.value).toBe(""); });
  it("未知创建结果保留原图与原编号，下一次主动重试使用同一请求编号", async () => { const f = await setup(); ctx.api.create.mockRejectedValueOnce(new LiveApiError(503, "DEPENDENCY_UNAVAILABLE", "lost")); await f.create(); const request = f.pendingId.value; expect(f.error.value).toContain("尚未确认"); expect(f.files.value).toHaveLength(1); expect(request).not.toBe(""); await f.create(); expect(ctx.api.create.mock.calls[1][1]).toBe(request); expect(ctx.api.create).toHaveBeenCalledTimes(2); });
  it("核对已有请求仅GET并打开原任务，不重新发识别", async () => { const f = await setup(); f.pendingId.value = id(2); ctx.api.list.mockResolvedValueOnce({ items: [job()] }); await f.checkPending(); expect(ctx.api.create).not.toHaveBeenCalled(); expect(ctx.router.push).toHaveBeenCalledWith(`/live/teacher/questions/recognitions/${id(1)}`); });
  it("未配置服务不能发送图片，其他读取仍可用", async () => { ctx.api.list.mockResolvedValue({ items: [], service: { configured: false, model: "qwen3-vl-plus" } }); const f = await setup(); await f.create(); expect(ctx.api.create).not.toHaveBeenCalled(); expect(f.service.value?.configured).toBe(false); });
  it("同一用户聚焦核验保留选择，换人清除原图且丢弃迟到结果", async () => { const f = await setup(); ctx.session.checking = true; ctx.session.user = null; ctx.session.scopeEpoch++; await flush(); expect(f.files.value).toHaveLength(1); expect(f.paused.value).toBe(true); ctx.session.checking = false; ctx.session.user = { id: id(10) }; await flush(); const pending = deferred<any>(); ctx.api.create.mockReturnValue(pending.promise); const write = f.create(); ctx.session.principalKey = `${id(20)}:teacher`; await flush(); expect(f.files.value).toHaveLength(0); pending.resolve(job()); await write; expect(ctx.router.push).not.toHaveBeenCalled(); expect(f.job.value).toBeNull(); });
  it("系统选择器关闭先触发同身份核验时仍接收文件，但核验结束前不上传", async () => {
    const f = await setup(), file = new File(["new image"], "新题图.png", { type: "image/png" });
    ctx.session.checking = true; ctx.session.user = null; ctx.session.scopeEpoch++;
    await flush();
    expect(f.paused.value).toBe(true);
    expect(f.selectionBlocked.value).toBe(false);
    expect(await f.select([file])).toBe(true);
    expect(f.files.value).toEqual([file]);
    await f.create();
    expect(ctx.api.create).not.toHaveBeenCalled();
    ctx.session.user = { id: id(10), role: "teacher" }; ctx.session.checking = false;
    await flush();
    expect(f.files.value).toEqual([file]);
    await f.create();
    expect(ctx.api.create).toHaveBeenCalledTimes(1);
    expect(ctx.api.create.mock.calls[0][0]).toEqual([file]);
  });
  it("核验期间的异步校验可以完成，同身份恢复不清空文件", async () => {
    const f = await setup(), pending = deferred<void>();
    ctx.validate.mockReturnValueOnce(pending.promise);
    const file = new File(["new image"], "等待校验.png", { type: "image/png" });
    const selected = f.select([file]);
    ctx.session.checking = true; ctx.session.user = null; ctx.session.scopeEpoch++;
    await flush(); pending.resolve();
    expect(await selected).toBe(true);
    expect(f.files.value).toEqual([file]);
    expect(f.paused.value).toBe(true);
    await f.create(); expect(ctx.api.create).not.toHaveBeenCalled();
    ctx.session.user = { id: id(10), role: "teacher" }; ctx.session.checking = false;
    await flush(); expect(f.files.value).toEqual([file]);
  });
  it.each(["换教师", "退出登录", "同一身份退出再登录"])("%s后迟到校验不能恢复旧文件或错误", async (scenario) => {
    const f = await setup(), pending = deferred<void>(); ctx.validate.mockReturnValueOnce(pending.promise);
    const selected = f.select([new File(["private image"], "旧题图.png", { type: "image/png" })]);
    ctx.session.principalKey = scenario === "换教师" ? `${id(20)}:teacher` : null;
    ctx.session.user = null;
    if (scenario === "同一身份退出再登录") { ctx.session.principalKey = `${id(10)}:teacher`; ctx.session.user = { id: id(10), role: "teacher" }; }
    pending.resolve();
    expect(await selected).toBe(false);
    expect(f.files.value).toHaveLength(0);
    expect(f.validating.value).toBe(false);
    expect(f.selectionBlocked.value).toBe(true);
    expect(f.selectionError.value).toBe("");
    expect(await f.select([new File(["new"], "不能重用旧工作区.png", { type: "image/png" })])).toBe(false);
    await f.create(); expect(ctx.api.create).not.toHaveBeenCalled();
  });
  it("页面卸载丢弃迟到校验及旧文件", async () => {
    const f = await setup(), pending = deferred<void>(); ctx.validate.mockReturnValueOnce(pending.promise);
    const selected = f.select([new File(["private image"], "卸载前.png", { type: "image/png" })]);
    scope.stop(); pending.resolve();
    expect(await selected).toBe(false);
    expect(f.files.value).toHaveLength(0);
    expect(f.validating.value).toBe(false);
    expect(f.selectionError.value).toBe("");
  });
  it("本地校验错误在同身份核验及列表重读后仍显示，重选成功才清除", async () => {
    const f = await setup(), file = new File(["broken"], "损坏图.png", { type: "image/png" });
    ctx.validate.mockRejectedValueOnce(new Error("图片损坏，请重新选择。"));
    expect(await f.select([file])).toBe(false);
    expect(f.files.value).toHaveLength(0);
    expect(f.selectionError.value).toContain("图片损坏");
    ctx.session.checking = true; ctx.session.user = null; ctx.session.scopeEpoch++;
    await flush();
    ctx.session.user = { id: id(10), role: "teacher" }; ctx.session.checking = false;
    await flush(); await f.load();
    expect(f.selectionError.value).toContain("图片损坏");
    expect(await f.select([file])).toBe(true);
    expect(f.selectionError.value).toBe("");
    expect(f.files.value).toEqual([file]);
    expect(ctx.api.create).not.toHaveBeenCalled();
  });
  it("新的选择不会被较早校验的失败或结束覆盖", async () => {
    const f = await setup(), pending = deferred<void>(); ctx.validate.mockReturnValueOnce(pending.promise);
    const old = f.select([new File(["old"], "旧图.png", { type: "image/png" })]);
    const latest = new File(["new"], "新图.png", { type: "image/png" });
    expect(await f.select([latest])).toBe(true);
    pending.reject(new Error("旧图损坏")); expect(await old).toBe(false);
    expect(f.files.value).toEqual([latest]); expect(f.selectionError.value).toBe("");
    expect(f.validating.value).toBe(false);
  });
  it("重试运行结果未知时只核对同一原请求，不能换编号重复计费", async () => { const f = await setup(true); ctx.api.run.mockRejectedValueOnce(new LiveApiError(503, "DEPENDENCY_UNAVAILABLE", "lost")); await f.run("recognize", ["image-1"]); const first = ctx.api.run.mock.calls[0]; await f.run("recognize", ["image-1"]); expect(ctx.api.run.mock.calls[1][1]).toBe(first[1]); expect(ctx.api.run.mock.calls[1][3]).toBe(first[3]); });
});
