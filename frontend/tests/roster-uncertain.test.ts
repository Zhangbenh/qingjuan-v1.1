import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { effectScope, nextTick, reactive, ref, type EffectScope } from "vue";
import { LiveApiError, StaleSessionError, mayHaveWritten } from "../src/live/http";
import { mayHaveWritten as questionMayHaveWritten } from "../src/live/questions/model";

const ctx = vi.hoisted(() => ({ session: {} as any, api: {} as any, route: {} as any }));
vi.mock("../src/live/session", () => ({ useLiveSession: () => ctx.session }));
vi.mock("../src/live/roster/api", () => ({ useRosterApi: () => ctx.api }));
vi.mock("vue-router", () => ({ useRoute: () => ctx.route, useRouter: () => ({ replace: vi.fn() }), onBeforeRouteUpdate: vi.fn() }));
vi.mock("../src/live/roster/draft-guard", () => ({ useDraftGuard: () => ({ allow: vi.fn().mockResolvedValue(true), pending: ref(false) }) }));
import { useClassWorkspace } from "../src/live/roster/flows";

const failures = [
  new LiveApiError(500, "INTERNAL_ERROR", "服务异常"),
  new LiveApiError(503, "DEPENDENCY_UNAVAILABLE", "依赖异常"),
  new LiveApiError(0, "NETWORK_ERROR", "网络中断"),
  new LiveApiError(201, "INVALID_RESPONSE", "响应损坏"),
  new StaleSessionError(),
];
let scope: EffectScope;
const flush = async () => { for (let i = 0; i < 6; i++) { await Promise.resolve(); await nextTick(); } };
beforeEach(() => {
  vi.spyOn(console, "warn").mockImplementation(() => {});
  scope = effectScope();
  ctx.route = reactive({ params: { classId: "source" }, query: {}, fullPath: "/live/teacher/classes/source" });
  ctx.session = reactive({ principalKey: "teacher-a:teacher", workspaceEpoch: 1, scopeEpoch: 1, user: { id: "teacher-a", role: "teacher" }, checking: false, error: "", busy: false });
  ctx.api = {
    getClass: vi.fn().mockResolvedValue({ id: "source", name: "来源班", schoolYear: "2035-2036", allowedActions: ["manageRoster"], updatedAt: "2026-11-13T00:00:00Z" }),
    listStudents: vi.fn().mockResolvedValue({ items: [], page: 1, pageSize: 20, total: 0 }),
    getTeachers: vi.fn().mockResolvedValue({ teachers: [], classUpdatedAt: "2026-11-13T00:00:00Z" }),
    createStudent: vi.fn(),
  };
});
afterEach(() => { scope.stop(); vi.restoreAllMocks(); });
async function editor() {
  const flow = scope.run(useClassWorkspace)!;
  await flush(); await flow.begin("newStudent");
  Object.assign(flow.form, { name: "待核对学生", loginName: "pending.student", identityNumber: "0009", password: "Fictional password 2026!", confirmation: "Fictional password 2026!" });
  return flow;
}

describe("名单新建的未知写入结果", () => {
  it("题库与名单共用公共结果分类，保持原题库导出兼容", () => {
    expect(questionMayHaveWritten).toBe(mayHaveWritten);
    failures.forEach(failure => expect(mayHaveWritten(failure)).toBe(true));
    for (const [status, code] of [[409, "DUPLICATE_LOGIN_NAME"], [422, "VALIDATION_ERROR"], [401, "SESSION_REQUIRED"], [403, "FORBIDDEN"], [0, "OPERATION_PENDING"]] as const)
      expect(mayHaveWritten(new LiveApiError(status, code, "明确拒绝"))).toBe(false);
  });
  it.each(failures)("新建结果未知时保留全部输入、提示先核对且只发送一次：%s", async failure => {
    const flow = await editor(), before = { ...flow.form };
    ctx.api.createStudent.mockRejectedValueOnce(failure);
    expect(await flow.save()).toBe(false);
    expect(flow.form).toEqual(before); expect(flow.editor.value).toBe("newStudent");
    expect(flow.editorError.value).toContain("先刷新名单核对");
    expect(flow.notice.value).toBe(""); expect(ctx.api.createStudent).toHaveBeenCalledTimes(1);
    await flush(); expect(ctx.api.createStudent).toHaveBeenCalledTimes(1);
  });
  it("同身份核验使写响应失效时保留输入与核对提示，不误报未创建", async () => {
    const flow = await editor();
    ctx.api.createStudent.mockImplementationOnce(async () => {
      ctx.session.scopeEpoch++; ctx.session.checking = true;
      throw new StaleSessionError();
    });
    expect(await flow.save()).toBe(false);
    expect(flow.form.identityNumber).toBe("0009"); expect(flow.editorError.value).toContain("新建结果尚未确认");
    ctx.session.checking = false; await flush();
    expect(flow.form.identityNumber).toBe("0009"); expect(ctx.api.createStudent).toHaveBeenCalledTimes(1);
  });
  it.each(["identity", "workspace", "class"])("迟到失败不进入另一个工作区：%s", async change => {
    const flow = await editor(); let reject!: (error: unknown) => void;
    ctx.api.createStudent.mockImplementationOnce(() => new Promise((_resolve, fail) => { reject = fail; }));
    const saving = flow.save();
    if (change === "identity") { ctx.session.principalKey = "teacher-b:teacher"; ctx.session.workspaceEpoch++; }
    if (change === "workspace") ctx.session.workspaceEpoch++;
    if (change === "class") ctx.route.params.classId = "different";
    reject(new LiveApiError(503, "DEPENDENCY_UNAVAILABLE", "迟到异常"));
    expect(await saving).toBe(false); expect(flow.editorError.value).toBe(""); expect(ctx.api.createStudent).toHaveBeenCalledTimes(1);
  });
  it("明确的重复账号拒绝保留原业务错误，不误称提交结果未知", async () => {
    const flow = await editor(); ctx.api.createStudent.mockRejectedValueOnce(new LiveApiError(409, "DUPLICATE_LOGIN_NAME", "重复"));
    expect(await flow.save()).toBe(false);
    expect(flow.editorError.value).toContain("登录名已存在"); expect(flow.editorErrorCode.value).toBe("DUPLICATE_LOGIN_NAME");
    expect(flow.form.loginName).toBe("pending.student"); expect(ctx.api.createStudent).toHaveBeenCalledTimes(1);
  });
});
