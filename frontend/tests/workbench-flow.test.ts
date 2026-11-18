import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { effectScope, nextTick, reactive, type EffectScope } from "vue";
import { LiveApiError } from "../src/live/http";
import { dashboard, dashboardTask } from "./workbench-support";
import { uuid } from "./task-support";

const ctx = vi.hoisted(() => ({ session: {} as any, api: {} as any }));
vi.mock("../src/live/session", () => ({ useLiveSession: () => ctx.session }));
vi.mock("../src/live/workbench/api", () => ({ useWorkbenchApi: () => ctx.api }));
import { useWorkbench } from "../src/live/workbench/flow";

let scope: EffectScope;
const owner = `${uuid(1)}:teacher`;
const flush = async () => { for (let n = 0; n < 8; n++) { await Promise.resolve(); await nextTick(); } };
function deferred<T>() { let resolve!: (value: T) => void; const promise = new Promise<T>(done => { resolve = done; }); return { promise, resolve }; }
beforeEach(() => {
  scope = effectScope(); vi.spyOn(console, "warn").mockImplementation(() => {});
  ctx.session = reactive({ principalKey: owner, user: { id: uuid(1), role: "teacher", name: "真实教师" }, checking: false, error: "", scopeEpoch: 1, workspaceEpoch: 1 });
  ctx.api = { get: vi.fn(async () => dashboard()) };
});
afterEach(() => { scope.stop(); vi.restoreAllMocks(); });
async function ready() { const f = scope.run(useWorkbench)!; await flush(); return f; }

describe("真实工作台流程、读取与恢复", () => {
  it("只读取A05并直接展示服务器全历史数字，不累计两个有界列表", async () => {
    ctx.api.get.mockResolvedValue(dashboard({ openTasks: 100, submittedSubmissions: 75, gradedSubmissions: 25, pendingSubmissions: 50 }));
    const f = await ready();
    expect(ctx.api.get).toHaveBeenCalledTimes(1); expect(ctx.api.get.mock.calls[0]![0]).toBeInstanceOf(AbortSignal);
    expect(f.data.value!.pendingSubmissions).toBe(50); expect(f.teacherName.value).toBe("真实教师");
    expect(f.data.value!.pendingTasks[0]!.taskId).toBe(f.data.value!.recentTasks[0]!.taskId);
  });
  it("首次失败无假零或假空列表，重试成功后显示真实结果", async () => {
    ctx.api.get.mockRejectedValueOnce(new LiveApiError(503, "DEPENDENCY_UNAVAILABLE", "不可用"));
    const f = await ready(); expect(f.data.value).toBeNull(); expect(f.error.value).toContain("服务暂时不可用");
    await f.load(); expect(f.error.value).toBe(""); expect(f.data.value!.submittedSubmissions).toBe(1);
  });
  it("同身份刷新失败保留上次统计时间，不将失败表现为清零", async () => {
    const f = await ready(), before = f.data.value;
    ctx.api.get.mockRejectedValue(new LiveApiError(503, "DEPENDENCY_UNAVAILABLE", "不可用"));
    await f.load(); expect(f.data.value).toBe(before); expect(f.error.value).toContain("服务暂时不可用"); expect(f.loading.value).toBe(false);
  });
  it("同人核验不清空旧内容，核验通过重读并更新真实姓名", async () => {
    const f = await ready(), before = f.data.value;
    ctx.session.checking = true; ctx.session.user = null; ctx.session.scopeEpoch++; await flush();
    expect(f.data.value).toBe(before); expect(ctx.api.get).toHaveBeenCalledTimes(1); expect(f.teacherName.value).toBe("真实教师");
    ctx.session.user = { id: uuid(1), role: "teacher", name: "更新姓名" }; ctx.session.checking = false; await flush();
    expect(ctx.api.get).toHaveBeenCalledTimes(2); expect(f.teacherName.value).toBe("更新姓名");
  });
  it("快速重复读取采用最新请求，取消旧读取且丢弃迟到响应", async () => {
    const wait = deferred<ReturnType<typeof dashboard>>(); ctx.api.get.mockImplementationOnce(() => wait.promise);
    const f = await ready(), signal = ctx.api.get.mock.calls[0]![0];
    await f.load(); expect(signal.aborted).toBe(true);
    wait.resolve(dashboard({ openTasks: 99 })); await flush(); expect(f.data.value!.openTasks).toBe(1);
  });
  it("核验期间返回的旧响应不可更新，核验后从服务器重读", async () => {
    const wait = deferred<ReturnType<typeof dashboard>>(); ctx.api.get.mockImplementationOnce(() => wait.promise);
    const f = await ready(); ctx.session.checking = true; ctx.session.scopeEpoch++; await flush();
    wait.resolve(dashboard({ openTasks: 99 })); await flush(); expect(f.data.value).toBeNull();
    ctx.session.checking = false; await flush(); expect(f.data.value!.openTasks).toBe(1);
  });
  it("换人、明确退出和同人新工作区立即清除，旧响应不可写回", async () => {
    const f = await ready(); const wait = deferred<ReturnType<typeof dashboard>>(); ctx.api.get.mockImplementationOnce(() => wait.promise); void f.load();
    ctx.session.principalKey = `${uuid(2)}:teacher`; ctx.session.user = { id: uuid(2), role: "teacher", name: "其他教师" }; ctx.session.workspaceEpoch++; await flush();
    expect(f.data.value).toBeNull(); expect(f.teacherName.value).toBe("");
    wait.resolve(dashboard()); await flush(); expect(f.data.value).toBeNull();
    ctx.session.principalKey = owner; ctx.session.user = { id: uuid(1), role: "teacher", name: "真实教师" }; await flush(); expect(f.data.value).toBeNull();
  });
  it("仅workspace变化也清空，同用户显式退出后不复用旧工作区", async () => {
    const f = await ready(); ctx.session.workspaceEpoch++; await flush(); expect(f.data.value).toBeNull(); expect(f.teacherName.value).toBe("");
  });
  it("非教师、核验失败和销毁后不再读取或恢复私有数据", async () => {
    ctx.session.user.role = "student"; const f = await ready(); expect(ctx.api.get).not.toHaveBeenCalled();
    scope.stop(); expect(f.data.value).toBeNull();
    scope = effectScope(); ctx.session.user.role = "teacher"; ctx.session.error = "连接失败"; const failed = await ready(); expect(ctx.api.get).not.toHaveBeenCalled(); expect(failed.data.value).toBeNull();
  });
  it("销毁页面取消在途读取，迟到结果不会还原数据", async () => {
    const wait = deferred<ReturnType<typeof dashboard>>(); ctx.api.get.mockImplementationOnce(() => wait.promise);
    const f = await ready(), signal = ctx.api.get.mock.calls[0]![0]; scope.stop();
    expect(signal.aborted).toBe(true); wait.resolve(dashboard()); await flush(); expect(f.data.value).toBeNull();
  });
  it("非法或不一致响应拒绝展示，之前合法结果保持", async () => {
    const f = await ready(), before = f.data.value;
    ctx.api.get.mockResolvedValue(dashboard({ pendingTasks: [dashboardTask(22, 0)] })); await f.load();
    expect(f.data.value).toBe(before); expect(f.error.value).toContain("工作台响应不完整");
  });
});
