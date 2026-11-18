import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { effectScope, nextTick, reactive, type EffectScope } from "vue";
import { clone } from "../src/live/student/model";
import type { StudentView } from "../src/live/student/types";
import { draft, receipt, sid, studentNow } from "./student-support";

const ctx = vi.hoisted(() => ({ session: {} as any, api: {} as any }));
vi.mock("../src/live/session", () => ({ useLiveSession: () => ctx.session }));
vi.mock("../src/live/student/api", () => ({ useStudentApi: () => ctx.api }));
import { useStudentTask } from "../src/live/student/task-flow";

let scope: EffectScope, server: StudentView, monotonic: number;
const offset = (milliseconds: number) => new Date(Date.parse(studentNow) + milliseconds).toISOString();
const settle = async () => { for (let index = 0; index < 8; index++) { await Promise.resolve(); await nextTick(); } };

beforeEach(() => {
  vi.useFakeTimers();
  monotonic = 100;
  vi.spyOn(performance, "now").mockImplementation(() => monotonic);
  vi.stubGlobal("window", new EventTarget());
  vi.stubGlobal("document", Object.assign(new EventTarget(), { visibilityState: "visible" }));
  vi.spyOn(console, "warn").mockImplementation(() => {});
  scope = effectScope();
  server = draft();
  ctx.session = reactive({ principalKey: `${sid(10)}:student`, user: { id: sid(10), role: "student" }, scopeEpoch: 1, checking: false, error: "" });
  ctx.api = { get: vi.fn(async () => clone(server)), start: vi.fn(), save: vi.fn(), submit: vi.fn(), receipt: vi.fn() };
});
afterEach(() => { scope.stop(); vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.useRealTimers(); });

async function ready() { const flow = scope.run(() => useStudentTask(sid(1)))!; await settle(); return flow; }

describe("学生说明页的截止边界与只读校准", () => {
  it.each([null, offset(600_000)])("个人截止早于统一截止%s时，静置会读回权限且不增加轮询或交卷", async closesAt => {
    Object.assign(server, { startedAt: offset(-58_000), timeLimitMinutes: 1, effectiveDeadlineAt: offset(2_000), closesAt });
    const flow = await ready();
    expect(flow.view.value?.canSave).toBe(true);
    expect(ctx.api.get).toHaveBeenCalledTimes(1);
    vi.setSystemTime("2099-01-01T00:00:00Z");
    monotonic += 1_000; await vi.advanceTimersByTimeAsync(1_000);
    expect(ctx.api.get).toHaveBeenCalledTimes(1);
    Object.assign(server, { serverNow: offset(2_000), canSave: false, canSubmit: false, readOnly: true, autoSubmitPending: true });
    monotonic += 1_000; await vi.advanceTimersByTimeAsync(1_000);
    expect(ctx.api.get).toHaveBeenCalledTimes(2);
    expect(flow.view.value?.canSave).toBe(false);
    expect(flow.view.value?.autoSubmitPending).toBe(true);
    monotonic += 60_000; await vi.advanceTimersByTimeAsync(60_000);
    expect(ctx.api.get).toHaveBeenCalledTimes(2);
    expect(ctx.api.start).not.toHaveBeenCalled();
    expect(ctx.api.save).not.toHaveBeenCalled();
    expect(ctx.api.submit).not.toHaveBeenCalled();
  });

  it("到期读回已提交状态，后续静置不再核对旧个人截止", async () => {
    Object.assign(server, { startedAt: offset(-58_000), timeLimitMinutes: 1, effectiveDeadlineAt: offset(2_000) });
    const flow = await ready();
    server = { taskId: sid(1), taskStudentId: sid(2), title: draft().title, taskStatus: "open", answerStatus: "submitted", serverNow: offset(2_000), availability: "active", effectiveDeadlineAt: offset(2_000), autoSubmitPending: false, readOnly: true, canStart: false, canSave: false, canSubmit: false, receipt: { ...receipt(), submittedAt: offset(2_000), submissionSource: "timeout" } };
    monotonic += 2_000; await vi.advanceTimersByTimeAsync(2_000);
    expect(flow.view.value?.answerStatus).toBe("submitted");
    monotonic += 60_000; await vi.advanceTimersByTimeAsync(60_000);
    expect(ctx.api.get).toHaveBeenCalledTimes(2);
    expect(ctx.api.submit).not.toHaveBeenCalled();
  });

  it("旧不限时任务不会因静置新增请求，销毁后不再核验", async () => {
    const flow = await ready();
    monotonic += 120_000; await vi.advanceTimersByTimeAsync(120_000);
    expect(flow.view.value?.canSave).toBe(true);
    expect(ctx.api.get).toHaveBeenCalledTimes(1);
    scope.stop(); window.dispatchEvent(new Event("focus"));
    await settle();
    expect(ctx.api.get).toHaveBeenCalledTimes(1);
  });
});
