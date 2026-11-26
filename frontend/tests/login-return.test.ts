import { afterEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { businessLoginReturn, importLoginReturn, liveLoginDestination, liveLoginRedirect } from "../src/live/login-return";
import { studentHome, teacherHome } from "../src/live/home";
import { useLiveSession } from "../src/live/session";

const id = "15a953fe-42b2-4973-8331-1ec012836edf";
const list = "/live/teacher/questions/imports";
const detail = `${list}/${id}`;
afterEach(() => vi.unstubAllGlobals());

describe("导入校对页的登录深链", () => {
  it("匿名深链保留批次和审核位置，登录教师后回到同一规范地址", () => {
    const query = new URLSearchParams({ reviewView: "draft", reviewSearch: "显微镜 甲", reviewItem: "midterm-q017" });
    const target = `${detail}?${query}`;
    const login = liveLoginRedirect(target, "登录已失效，请重新登录。");
    expect(login).toEqual({ path: "/live/login", query: { reason: "登录已失效，请重新登录。", returnTo: target } });
    expect(liveLoginDestination("teacher", login.query.returnTo)).toBe(target);
    expect(importLoginReturn(target)).toBe(target);
  });

  it("批次列表只保留契约允许的筛选分页，不接受审核页和外部跳转字段", () => {
    const result = importLoginReturn(`${list}?page=3&pageSize=50&bookId=${id}&status=partially_failed&reviewItem=q1&redirect=https://example.com&returnTo=/live/account`)!;
    expect(new URL(result, "https://qingjuan.invalid").searchParams).toEqual(new URLSearchParams({ page: "3", pageSize: "50", bookId: id, status: "partially_failed" }));
    expect(importLoginReturn(`${detail}?reviewView=draft&page=2&bookId=${id}&returnTo=//example.com`)).toBe(`${detail}?reviewView=draft`);
  });

  it("重复或非法筛选不被恢复为新条件，合法的其他位置仍保留", () => {
    expect(importLoginReturn(`${detail}?reviewView=draft&reviewView=confirmed&reviewItem=q7&reviewSearch=a&reviewSearch=b`)).toBe(`${detail}?reviewItem=q7`);
    expect(importLoginReturn(`${list}?page=0&pageSize=101&status=unknown&bookId=not-a-uuid`)).toBe(list);
    expect(importLoginReturn(`${list}?page=1&page=2&pageSize=20`)).toBe(`${list}?pageSize=20`);
    expect(importLoginReturn(`${list}?page=999999999999999999999&pageSize=1.5&status=completed`)).toBe(`${list}?status=completed`);
  });

  it("长文本及编码控制字符不会进入恢复地址", () => {
    expect(importLoginReturn(`${detail}?reviewSearch=${"a".repeat(201)}&reviewItem=${"b".repeat(101)}`)).toBe(detail);
    expect(importLoginReturn(`${detail}?reviewSearch=%0Asecret&reviewItem=q1`)).toBe(`${detail}?reviewItem=q1`);
    expect(importLoginReturn(`${detail}?reviewSearch=%5Cevil&reviewItem=q1`)).toBe(`${detail}?reviewItem=q1`);
    expect(importLoginReturn(`${detail}?reviewSearch=${"a".repeat(4096)}`)).toBeUndefined();
  });

  it.each([
    "https://example.com/live/teacher/questions/imports",
    "//example.com/live/teacher/questions/imports",
    `${list}\\evil`,
    `${list}\n`,
    `${detail}#https://example.com`,
    `${list}/not-a-uuid`,
    `${detail}/edit`,
    `${detail}/..`,
    `${list}/%2e%2e`,
    `${list}/%2f%2fexample.com`,
    "/live/teacher/questions/imports-extra",
    "/teacher/questions/imports",
    "/live/teacher/classes",
    "/live/account",
    "/live/login?returnTo=/live/teacher/questions/imports",
  ])("拒绝白名单之外的返回地址：%s", (target) => {
    expect(importLoginReturn(target)).toBeUndefined();
    expect(liveLoginDestination("teacher", target)).toBe(teacherHome);
  });

  it.each([undefined, null, 1, {}, [detail], [detail, list]])("非单字符串返回参数不授予导航：%j", (value) => {
    expect(importLoginReturn(value)).toBeUndefined();
    expect(liveLoginDestination("teacher", value)).toBe(teacherHome);
  });

  it("学生登录忽略教师校对地址，普通登录仍进入原角色首页", () => {
    expect(liveLoginDestination("student", `${detail}?reviewView=draft`)).toBe(studentHome);
    expect(liveLoginDestination("teacher", undefined)).toBe(teacherHome);
    expect(liveLoginDestination("student", undefined)).toBe(studentHome);
    expect(liveLoginRedirect("/live/account", "登录已失效")).toEqual({ path: "/live/login", query: { reason: "登录已失效" } });
    expect(liveLoginRedirect("/live/teacher/classes")).toEqual({ path: "/live/login", query: {} });
  });

  it.each([
    [401, "SESSION_REQUIRED", false],
    [503, "DEPENDENCY_UNAVAILABLE", true],
  ] as const)("主动退出返回%s时，仅失去身份的请求需要离开旧工作区", async (status, code, retained) => {
    setActivePinia(createPinia());
    const now = "2026-11-18T01:00:00.000000Z";
    const auth = { authenticated: true, user: { id, name: "测试教师", role: "teacher", loginName: "test-user", identityNumber: null, status: "active", updatedAt: now, currentClass: null }, session: { authenticatedAt: now, lastSeenAt: now, idleExpiresAt: now, absoluteExpiresAt: now }, csrfToken: "a".repeat(43), serverTime: now };
    const request = vi.fn().mockResolvedValueOnce(new Response(JSON.stringify(auth), { headers: { "Content-Type": "application/json" } }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ error: { code, message: "测试退出失败" }, traceId: "logout-test" }), { status }));
    vi.stubGlobal("fetch", request);
    const session = useLiveSession(); await session.refresh();
    await expect(session.logout()).rejects.toMatchObject({ code });
    expect(!!session.user).toBe(retained);
    expect(session.busy).toBe(false);
    expect(request.mock.calls.filter(([path]) => path.endsWith("/auth/logout"))).toHaveLength(1);
  });
});

describe("业务失效时在本标签页保留答题或阅卷位置", () => {
  it("学生只恢复任务与单个合法题号", () => {
    const path = `/live/student/tasks/${id}/answer`;
    expect(businessLoginReturn({ path, query: { q: id, returnTo: "/anything", private: "测试输入" } }, "student")).toBe(`${path}?q=${id}`);
    expect(businessLoginReturn({ path, query: { q: [id, id] } }, "student")).toBe(path);
    expect(businessLoginReturn({ path: `${path.toUpperCase()}/`, query: {} }, "student")).toBe(path);
    expect(businessLoginReturn({ path, query: { q: id } }, "teacher")).toBeUndefined();
    expect(liveLoginRedirect(path).query).toEqual({});
  });
  it("教师只恢复合法的阅卷定位，拒绝其他路由", () => {
    const path = `/live/teacher/tasks/${id}/grading`;
    expect(businessLoginReturn({ path, query: { mode: "question", paperItemId: id, taskStudentId: id, answerId: id, redirect: "//other.invalid" } }, "teacher"))
      .toBe(`${path}?mode=question&reviewStatus=pending&pageSize=20&paperItemId=${id}&taskStudentId=${id}&answerId=${id}`);
    expect(businessLoginReturn({ path: "/live/teacher/questions/new", query: {} }, "teacher")).toBeUndefined();
    expect(businessLoginReturn({ path, query: {} }, "student")).toBeUndefined();
  });
});
