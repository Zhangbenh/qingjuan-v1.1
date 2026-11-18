import { afterEach, describe, expect, it, vi } from "vitest";
import { effectScope } from "vue";
import { assertPublishResult, assertTaskDetail, assertTaskPage, normalizePublish } from "../src/live/tasks/model";
import { readPending } from "../src/live/tasks/pending";
import { availabilityAt, beijingInput, beijingToUtc, formatBeijing, sameInstant, timingFromForm, useTaskClock } from "../src/live/tasks/timing";
import { body, task, time, uuid } from "./task-support";
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.useRealTimers(); });
describe("时限配置与服务器响应", () => {
  it("北京时间转换不依赖操作系统时区，拒绝无效日期与小数时长", () => {
    expect(beijingToUtc("2026-11-11 09:00:00")).toBe("2026-11-11T01:00:00.000Z");
    expect(beijingInput("2026-11-11T01:00:00Z")).toBe("2026-11-11 09:00:00");
    expect(formatBeijing(time)).toContain("09:00:00 北京时间");
    expect(() => beijingToUtc("2026-02-30 09:00:00")).toThrow();
    for (const value of ["1.5", "0", "-1", "2147483648", "abc"]) expect(() => timingFromForm({ opensAt: "", closesAt: "", timeLimitMinutes: value })).toThrow();
    expect(timingFromForm({ opensAt: "", closesAt: "", timeLimitMinutes: "2147483647" }).timeLimitMinutes).toBe(2147483647);
    expect(timingFromForm({ opensAt: "2000-01-01 09:00:00", closesAt: "", timeLimitMinutes: "" }).opensAt).toBe("2000-01-01T01:00:00.000Z");
    expect(() => timingFromForm({ opensAt: "2026-11-11 09:00:00", closesAt: "2026-11-11 09:00:00" })).toThrow();
  });
  it("四状态在边界精确切换，手动结束优先，个人时长不结束整个任务", () => {
    const t = { ...task(), opensAt: "2026-11-11T01:10:00Z", closesAt: "2026-11-11T02:00:00Z", timeLimitMinutes: 1 };
    expect(availabilityAt(t, Date.parse(time))).toBe("scheduled");
    expect(availabilityAt(t, Date.parse(t.opensAt))).toBe("active");
    expect(availabilityAt(t, Date.parse("2026-11-11T01:30:00Z"))).toBe("active");
    expect(availabilityAt(t, Date.parse(t.closesAt))).toBe("expired");
    expect(availabilityAt({ ...t, status: "closed" }, Date.parse(time))).toBe("closed");
  });
  it("合法微秒窗口与serverNow不能按毫秒截断后误拒", () => {
    const b = { ...body(), opensAt: "2026-11-11T01:00:00.000001Z", closesAt: "2026-11-11T01:00:00.000002Z" };
    const t = task(b); t.serverNow = "2026-11-11T01:00:00.000000Z"; t.availability = "scheduled";
    expect(() => assertTaskDetail(t)).not.toThrow();
    t.serverNow = b.opensAt; t.availability = "active"; expect(() => assertTaskDetail(t)).not.toThrow();
    t.serverNow = b.closesAt; t.availability = "expired"; expect(() => assertTaskDetail(t)).not.toThrow();
    t.availability = "active"; expect(() => assertTaskDetail(t)).toThrow();
  });
  it("规范化与回执核对包含三项时限，保留原CAS微秒，比较UTC等价时刻", () => {
    const b = normalizePublish({ ...body(), opensAt: "2026-11-11T09:10:00.123456+08:00", closesAt: "2026-11-11T10:00:00+08:00", timeLimitMinutes: 30 });
    expect(b.opensAt).toBe("2026-11-11T01:10:00.123456Z"); expect(b.expectedPaperUpdatedAt).toBe(time);
    expect(sameInstant(b.opensAt, "2026-11-11T01:10:00.123457Z")).toBe(false);
    const t = task(b); expect(() => assertPublishResult({ task: t, replayed: false }, b, uuid(1))).not.toThrow();
    t.timeLimitMinutes = 31; expect(() => assertPublishResult({ task: t, replayed: false }, b, uuid(1))).toThrow();
  });
  it("Summary依赖分页serverNow，详情依赖自身serverNow，错误状态不能混入", () => {
    const t = task(); const { serverNow, ...summary } = t;
    const page = { serverNow, items: [summary], page: 1, pageSize: 20, total: 1 };
    expect(() => assertTaskPage(page, { page: 1, pageSize: 20, keyword: "" })).not.toThrow();
    page.items[0]!.availability = "expired"; expect(() => assertTaskPage(page, { page: 1, pageSize: 20, keyword: "" })).toThrow();
    const incomplete = { ...task(), opensAt: undefined }; expect(() => assertTaskDetail(incomplete)).toThrow();
    expect(() => assertTaskDetail({ ...task(), serverNow: undefined })).toThrow();
  });
  it.each(["pending", "confirmed"] as const)("旧v1%s原槽升级补NULL，编号与阶段不变", phase => {
    const { opensAt: _, closesAt: __, timeLimitMinutes: ___, ...legacyBody } = body();
    const key = `qingjuan-publish-pending:v1:${uuid(1)}`, store = new Map([[key, JSON.stringify({ version: 1, ownerId: uuid(1), phase, body: legacyBody, ...(phase === "confirmed" ? { taskId: uuid(20) } : {}) })]]);
    vi.stubGlobal("sessionStorage", { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => store.set(k, v) });
    expect(readPending(uuid(1))).toMatchObject({ version: 2, phase, body: body() });
    expect(JSON.parse(store.get(key)!).version).toBe(2); expect(store.size).toBe(1); expect(readPending(uuid(2))).toBeNull();
  });
});
describe("基于服务器锚点的显示时钟", () => {
  it("改电脑时间不改状态，静置不轮询，边界只校准一次，销毁移除监听", async () => {
    vi.useFakeTimers(); let monotonic = 100;
    vi.spyOn(performance, "now").mockImplementation(() => monotonic);
    const win = new EventTarget(), doc = Object.assign(new EventTarget(), { visibilityState: "visible" });
    vi.stubGlobal("window", win); vi.stubGlobal("document", doc);
    const calibrate = vi.fn().mockResolvedValue(undefined), scope = effectScope();
    const boundary = "2026-11-11T01:01:00Z";
    const clock = scope.run(() => useTaskClock(() => [boundary], calibrate))!;
    clock.sync("2026-11-11T01:00:00Z"); const initial = clock.now.value;
    vi.setSystemTime("2099-01-01T00:00:00Z"); await vi.advanceTimersByTimeAsync(30_000);
    expect(clock.now.value).toBe(initial); expect(calibrate).not.toHaveBeenCalled();
    monotonic += 60_000; clock.tick(); await Promise.resolve(); expect(calibrate).toHaveBeenCalledTimes(1);
    monotonic += 120_000; await vi.advanceTimersByTimeAsync(120_000); expect(calibrate).toHaveBeenCalledTimes(1);
    win.dispatchEvent(new Event("focus")); await Promise.resolve(); expect(calibrate).toHaveBeenCalledTimes(2);
    scope.stop(); win.dispatchEvent(new Event("focus")); await vi.advanceTimersByTimeAsync(120_000); expect(calibrate).toHaveBeenCalledTimes(2);
  });
});
