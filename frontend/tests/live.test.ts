import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { useLiveSession } from "../src/live/session";
import { liveRequest, LiveApiError, StaleSessionError } from "../src/live/http";
import { classFiltersFromQuery, classFiltersQuery } from "../src/live/class-filters";
import type { AuthState } from "../src/live/types";

const now = "2026-11-10T04:00:00.000000Z";
const anonymous = (): AuthState => ({ authenticated: false, user: null, session: null, csrfToken: "a".repeat(43), serverTime: now });
function authenticated(role: "teacher" | "student" = "teacher"): AuthState {
  return {
    authenticated: true,
    user: { id: role === "teacher" ? "teacher-a" : "student-a", name: role === "teacher" ? "测试教师" : "测试学生", role, loginName: "test-user", identityNumber: null, status: "active", updatedAt: now, currentClass: null },
    session: { authenticatedAt: now, lastSeenAt: now, idleExpiresAt: now, absoluteExpiresAt: now },
    csrfToken: "b".repeat(43), serverTime: now,
  };
}
function ok(data: unknown) { return new Response(JSON.stringify(data), { status: 200, headers: { "Content-Type": "application/json" } }); }
function failure(status: number, code: string) { return new Response(JSON.stringify({ error: { code, message: "测试错误" }, traceId: "trace-test" }), { status }); }
function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => { resolve = done; });
  return { promise, resolve };
}
let fetchMock: ReturnType<typeof vi.fn>;
beforeEach(() => { setActivePinia(createPinia()); fetchMock = vi.fn(); vi.stubGlobal("fetch", fetchMock); });
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

describe("真实服务会话与请求边界", () => {
  it("先匿名/me，再带CSRF登录；密码不trim，不重发写请求", async () => {
    fetchMock.mockResolvedValueOnce(ok(anonymous())).mockResolvedValueOnce(ok(authenticated()));
    const session = useLiveSession();
    await session.login("test-user", "  密码原文  ");
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(fetchMock.mock.calls[0]?.[0]).toBe("/api/v1/me");
    const [path, init] = fetchMock.mock.calls[1]!;
    expect(path).toBe("/api/v1/auth/login");
    expect(init.credentials).toBe("same-origin");
    expect(init.cache).toBe("no-store");
    expect(init.headers.get("X-CSRF-Token")).toBe("a".repeat(43));
    expect(JSON.parse(init.body)).toEqual({ loginName: "test-user", password: "  密码原文  " });
    expect(session.user?.role).toBe("teacher");
    expect(session.state?.csrfToken).toBe("b".repeat(43));
  });
  it("连接失败没有演示身份回退，也不会发出登录POST", async () => {
    fetchMock.mockRejectedValue(new TypeError("unavailable"));
    const session = useLiveSession();
    await expect(session.login("test-user", "password")).rejects.toMatchObject({ code: "SESSION_UNAVAILABLE" });
    expect(session.user).toBeNull();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(session.error).toContain("无法连接服务");
  });
  it("密码错误仍是匿名状态，CSRF失效清理本地状态且不重发写请求", async () => {
    fetchMock.mockResolvedValueOnce(ok(anonymous())).mockResolvedValueOnce(failure(401, "INVALID_CREDENTIALS")).mockResolvedValueOnce(failure(403, "CSRF_INVALID"));
    const session = useLiveSession();
    await expect(session.login("test-user", "wrong")).rejects.toMatchObject({ code: "INVALID_CREDENTIALS" });
    expect(session.state?.authenticated).toBe(false);
    await expect(session.login("test-user", "password")).rejects.toMatchObject({ code: "CSRF_INVALID" });
    expect(session.state).toBeNull();
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });
  it("匿名引导期间重复点击也只会发送一次登录", async () => {
    const bootstrap = deferred<Response>();
    const posted = deferred<Response>();
    fetchMock.mockReturnValueOnce(bootstrap.promise).mockReturnValueOnce(posted.promise);
    const session = useLiveSession();
    const first = session.login("test-user", "password");
    const second = session.login("test-user", "password");
    const completed = Promise.allSettled([first, second]);
    bootstrap.resolve(ok(anonymous()));
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    posted.resolve(ok(authenticated()));
    const results = await completed;
    expect(results.filter((x) => x.status === "fulfilled")).toHaveLength(1);
    expect(results.filter((x) => x.status === "rejected")).toEqual([expect.objectContaining({ reason: expect.objectContaining({ code: "OPERATION_PENDING" }) })]);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
  it("注销失败保留身份，后端成功之后才清除身份", async () => {
    fetchMock.mockResolvedValueOnce(ok(authenticated())).mockResolvedValueOnce(failure(503, "DEPENDENCY_UNAVAILABLE")).mockResolvedValueOnce(ok({ authenticated: false }));
    const session = useLiveSession();
    await session.refresh();
    await expect(session.logout()).rejects.toBeInstanceOf(LiveApiError);
    expect(session.user?.role).toBe("teacher");
    await session.logout();
    expect(session.user).toBeNull();
    expect(session.state).toBeNull();
  });
  it("改密失败不退出，成功清除身份和旧CSRF", async () => {
    fetchMock.mockResolvedValueOnce(ok(authenticated())).mockResolvedValueOnce(failure(422, "CURRENT_PASSWORD_INVALID")).mockResolvedValueOnce(ok({ authenticated: false, requiresLogin: true }));
    const session = useLiveSession();
    await session.refresh();
    await expect(session.changePassword("wrong", "这是新的足够长的测试密码内容")).rejects.toMatchObject({ code: "CURRENT_PASSWORD_INVALID" });
    expect(session.user?.role).toBe("teacher");
    await session.changePassword("current", "这是新的足够长的测试密码内容");
    expect(fetchMock.mock.calls[2]?.[0]).toBe("/api/v1/me/password");
    expect(fetchMock.mock.calls[2]?.[1].method).toBe("PUT");
    expect(session.state).toBeNull();
  });
  it("切换Cookie身份后旧班级响应不能进入新学生会话", async () => {
    const oldRequest = deferred<Response>();
    fetchMock.mockResolvedValueOnce(ok(authenticated())).mockReturnValueOnce(oldRequest.promise).mockResolvedValueOnce(ok(authenticated("student")));
    const session = useLiveSession();
    await session.refresh();
    const epoch = session.scopeEpoch;
    const pending = session.authorizedRequest("/teacher/classes?page=1&pageSize=20&status=active&scope=visible");
    const rejected = expect(pending).rejects.toBeInstanceOf(StaleSessionError);
    await session.refresh();
    oldRequest.resolve(ok({ items: [{ name: "旧教师私有班级" }], page: 1, pageSize: 20, total: 1 }));
    await rejected;
    expect(session.user?.role).toBe("student");
    expect(session.scopeEpoch).toBeGreaterThan(epoch);
  });
  it("切回浏览器不核验或改变工作区，受保护读取会绑定当前会话令牌", async () => {
    const windowEvents = new EventTarget();
    const documentEvents = Object.assign(new EventTarget(), { visibilityState: "visible" });
    vi.stubGlobal("window", windowEvents);
    vi.stubGlobal("document", documentEvents);
    vi.stubGlobal("BroadcastChannel", undefined);
    fetchMock.mockResolvedValueOnce(ok(authenticated())).mockResolvedValueOnce(ok({ items: [] }));
    const session = useLiveSession();
    await session.refresh();
    const stop = session.beginBrowserSync();
    try {
      const epoch = session.scopeEpoch;
      windowEvents.dispatchEvent(new Event("focus"));
      documentEvents.dispatchEvent(new Event("visibilitychange"));
      await session.ensureSession();
      expect(session.user?.role).toBe("teacher");
      expect(session.checking).toBe(false);
      expect(session.scopeEpoch).toBe(epoch);
      expect(fetchMock).toHaveBeenCalledTimes(1);
      await session.authorizedRequest("/teacher/classes");
      expect(fetchMock).toHaveBeenCalledTimes(2);
      expect(fetchMock.mock.calls[1]![1].headers.get("X-CSRF-Token")).toBe("b".repeat(43));
    } finally { stop(); }
  });
  it.each(["SESSION_REQUIRED", "SESSION_EXPIRED"])("%s 拒绝后一次性回到同一账号的页，不重发原写入", async (code) => {
    const session = useLiveSession(), discard = vi.fn();
    const stop = session.beginBrowserSync(discard, () => "/live/student/tasks/original/answer");
    try {
      fetchMock.mockResolvedValueOnce(ok(authenticated("student"))).mockResolvedValueOnce(failure(401, code))
        .mockResolvedValueOnce(ok(anonymous())).mockResolvedValueOnce(ok(authenticated("student")));
      await session.refresh();
      await expect(session.authorizedRequest("/student/tasks/original/submit", { method: "POST" })).rejects.toMatchObject({ code });
      expect(session.loginRecoveryPath()).toBeUndefined();
      expect(session.user).toBeNull();
      await session.login("test-user", "password");
      expect(session.loginRecoveryPath()).toBe("/live/student/tasks/original/answer");
      session.finishLoginRecovery();
      expect(session.loginRecoveryPath()).toBeUndefined();
      expect(discard).not.toHaveBeenCalled();
      expect(fetchMock.mock.calls.filter(([path]) => path.endsWith("/submit"))).toHaveLength(1);
    } finally { stop(); }
  });
  it.each(["teacher", "student"] as const)("业务令牌失配先核对 Cookie，新身份 %s 才挂载相应工作区", async (role) => {
    const discarded = vi.fn(), session = useLiveSession();
    const stop = session.beginBrowserSync(discarded, () => "/live/teacher/tasks/original/grading");
    try {
      const check = deferred<Response>();
      fetchMock.mockResolvedValueOnce(ok(authenticated())).mockResolvedValueOnce(failure(403, "CSRF_INVALID")).mockReturnValueOnce(check.promise);
      await session.refresh();
      const originalWorkspace = session.workspaceEpoch;
      await expect(session.authorizedRequest("/teacher/classes")).rejects.toMatchObject({ code: "CSRF_INVALID" });
      expect(session.user).toBeNull();
      expect(session.checking).toBe(true);
      check.resolve(ok(authenticated(role)));
      await session.ensureSession();
      expect(session.user?.role).toBe(role);
      expect(session.loginRecoveryPath()).toBeUndefined();
      expect(discarded).toHaveBeenCalledTimes(role === "teacher" ? 0 : 1);
      expect(session.workspaceEpoch === originalWorkspace).toBe(role === "teacher");
      expect(fetchMock.mock.calls.map(([path]) => path)).toEqual(["/api/v1/me", "/api/v1/teacher/classes", "/api/v1/me"]);
    } finally { stop(); }
  });
  it("重登为另一个账号丢弃原位置和恢复内存", async () => {
    const session = useLiveSession(), discard = vi.fn();
    const stop = session.beginBrowserSync(discard, () => "/live/student/tasks/original/answer");
    try {
      const other = authenticated("student");
      if (other.authenticated) other.user.id = "student-b";
      fetchMock.mockResolvedValueOnce(ok(authenticated("student"))).mockResolvedValueOnce(failure(401, "SESSION_EXPIRED"))
        .mockResolvedValueOnce(ok(anonymous())).mockResolvedValueOnce(ok(other));
      await session.refresh();
      await expect(session.authorizedRequest("/student/tasks/original")).rejects.toMatchObject({ code: "SESSION_EXPIRED" });
      await session.login("test-user", "password");
      expect(session.user?.id).toBe("student-b");
      expect(session.loginRecoveryPath()).toBeUndefined();
      expect(discard).toHaveBeenCalledTimes(1);
    } finally { stop(); }
  });
  it("另一标签页换身份时，迟到登录响应不能恢复旧教师", async () => {
    class TestChannel extends EventTarget {
      static current: TestChannel;
      constructor(_name: string) { super(); TestChannel.current = this; }
      postMessage() {}
      close() {}
    }
    vi.stubGlobal("window", new EventTarget());
    vi.stubGlobal("document", Object.assign(new EventTarget(), { visibilityState: "visible" }));
    vi.stubGlobal("BroadcastChannel", TestChannel);
    const posted = deferred<Response>();
    fetchMock.mockResolvedValueOnce(ok(anonymous())).mockReturnValueOnce(posted.promise).mockResolvedValueOnce(ok(authenticated("student")));
    const session = useLiveSession();
    await session.refresh();
    const stop = session.beginBrowserSync();
    try {
      const pending = session.login("test-user", "password");
      const rejected = expect(pending).rejects.toBeInstanceOf(StaleSessionError);
      await vi.waitFor(() => expect(session.busy).toBe(true));
      TestChannel.current.dispatchEvent(new MessageEvent("message", { data: { type: "session-changed" } }));
      expect(session.user).toBeNull();
      posted.resolve(ok(authenticated()));
      await rejected;
      await session.ensureSession();
      expect(session.user?.role).toBe("student");
      expect(fetchMock).toHaveBeenCalledTimes(3);
    } finally { stop(); }
  });
  it("会话撤销后清理身份，仍保留可解释的错误", async () => {
    fetchMock.mockResolvedValueOnce(ok(authenticated())).mockResolvedValueOnce(failure(401, "SESSION_REVOKED"));
    const session = useLiveSession();
    await session.refresh();
    const discard = vi.fn(), stop = session.beginBrowserSync(discard, () => "/live/teacher/tasks/original/grading");
    try {
      await expect(session.authorizedRequest("/teacher/classes?page=1&pageSize=20&status=active&scope=visible")).rejects.toMatchObject({ code: "SESSION_REVOKED" });
      expect(session.user).toBeNull();
      expect(session.error).toContain("登录已失效");
      expect(discard).toHaveBeenCalledTimes(1);
    } finally { stop(); }
  });
  it("跨标签明确退出通知清理工作区恢复仓，普通核验不调用该清理", async () => {
    class TestChannel extends EventTarget {
      static current: TestChannel;
      posts: unknown[] = [];
      constructor(_name: string) { super(); TestChannel.current = this; }
      postMessage(value: unknown) { this.posts.push(value); }
      close() {}
    }
    vi.stubGlobal("window", new EventTarget());
    vi.stubGlobal("document", Object.assign(new EventTarget(), { visibilityState: "visible" }));
    vi.stubGlobal("BroadcastChannel", TestChannel);
    fetchMock.mockImplementation(async () => ok(authenticated("student")));
    const session = useLiveSession(); await session.refresh(); const clearRecovery = vi.fn(); const stop = session.beginBrowserSync(clearRecovery);
    try {
      TestChannel.current.dispatchEvent(new MessageEvent("message", { data: { type: "session-changed" } }));
      await session.ensureSession(); expect(clearRecovery).not.toHaveBeenCalled();
      TestChannel.current.dispatchEvent(new MessageEvent("message", { data: { type: "session-changed", reason: "logout" } }));
      expect(clearRecovery).toHaveBeenCalledTimes(1); await session.ensureSession();
      fetchMock.mockResolvedValueOnce(ok({ authenticated: false })); await session.logout();
      expect(TestChannel.current.posts).toContainEqual({ type: "session-changed", reason: "logout" });
    } finally { stop(); }
  });
  it("保留服务错误码、追踪号和限流时间", async () => {
    fetchMock.mockResolvedValue(new Response(JSON.stringify({ error: { code: "RATE_LIMITED", message: "请稍后", retryAfterSeconds: 45 }, traceId: "trace-test" }), { status: 429 }));
    await expect(liveRequest("/me")).rejects.toMatchObject({ status: 429, code: "RATE_LIMITED", traceId: "trace-test", retryAfterSeconds: 45 });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
  it("跨标签明确退出后即使核验仍是同一教师，也销毁旧工作区并拒绝迟到响应", async () => {
    class TestChannel extends EventTarget {
      static current: TestChannel;
      constructor(_name: string) { super(); TestChannel.current = this; }
      postMessage() {}
      close() {}
    }
    vi.stubGlobal("window", new EventTarget());
    vi.stubGlobal("document", Object.assign(new EventTarget(), { visibilityState: "visible" }));
    vi.stubGlobal("BroadcastChannel", TestChannel);
    const previousRead = deferred<Response>(), recheck = deferred<Response>();
    fetchMock.mockResolvedValueOnce(ok(authenticated())).mockReturnValueOnce(previousRead.promise).mockReturnValueOnce(recheck.promise);
    const session = useLiveSession(); await session.refresh();
    const initialWorkspace = session.workspaceEpoch, owner = session.principalKey;
    const oldRead = session.authorizedRequest("/teacher/tasks?page=1&pageSize=20");
    const rejected = expect(oldRead).rejects.toBeInstanceOf(StaleSessionError);
    const clearRecovery = vi.fn(), stop = session.beginBrowserSync(clearRecovery);
    try {
      TestChannel.current.dispatchEvent(new MessageEvent("message", { data: { type: "session-changed", reason: "logout" } }));
      expect(clearRecovery).toHaveBeenCalledTimes(1);
      expect(session.principalKey).toBeNull();
      expect(session.workspaceEpoch).toBeGreaterThan(initialWorkspace);
      expect(session.checking).toBe(true);
      recheck.resolve(ok(authenticated())); await session.ensureSession();
      expect(session.principalKey).toBe(owner);
      expect(session.workspaceEpoch).toBeGreaterThan(initialWorkspace + 1);
      previousRead.resolve(ok({ items: [{ title: "旧工作区任务" }] })); await rejected;
      expect(fetchMock).toHaveBeenCalledTimes(3);
    } finally { stop(); }
  });
});

describe("班级筛选网址契约", () => {
  it("过滤非法页码、年级和非连续学年，保留全部既有筛选", () => {
    expect(classFiltersFromQuery({ page: "0", pageSize: "101", gradeLevel: "13", schoolYear: "2026-2028", status: "all", scope: "managed", keyword: "科学" })).toEqual({ page: 1, pageSize: 20, keyword: "科学", status: "all", scope: "managed" });
    const filters = classFiltersFromQuery({ page: "2", pageSize: "50", gradeLevel: "5", schoolYear: "2026-2027", status: "archived", scope: "teaching" });
    expect(classFiltersFromQuery(classFiltersQuery(filters))).toEqual(filters);
  });
});
