import { beforeEach, afterEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { useLiveSession } from "../src/live/session";
import { useRosterApi } from "../src/live/roster/api";
import { validateClass, validatePassword, validateStudent, validateMoveTarget } from "../src/live/roster/validation";
const timestamp = "2026-11-10T06:00:00.123456Z";
const auth = (id = "teacher-a") => ({ authenticated: true, user: { id, name: "教师", loginName: "teacher", role: "teacher", status: "active", updatedAt: timestamp, identityNumber: null, currentClass: null }, csrfToken: "t".repeat(43), serverTime: timestamp, session: { authenticatedAt: timestamp, lastSeenAt: timestamp, idleExpiresAt: timestamp, absoluteExpiresAt: timestamp } });
const response = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status });
let fetchMock: ReturnType<typeof vi.fn>;
beforeEach(() => { setActivePinia(createPinia()); fetchMock = vi.fn(); vi.stubGlobal("fetch", fetchMock); });
afterEach(() => vi.unstubAllGlobals());
async function ready() { const session = useLiveSession(); fetchMock.mockResolvedValueOnce(response(auth())); await session.refresh(); return { session, api: useRosterApi() }; }

describe("名单接口与编辑基线", () => {
  it("同用户重新核验保留工作区；失败隐藏数据但保留原工作区归属；换人才清草稿", async () => {
    const { session } = await ready();
    const key = session.workspaceEpoch;
    fetchMock.mockResolvedValueOnce(response(auth())); await session.refresh(); expect(session.workspaceEpoch).toBe(key);
    fetchMock.mockRejectedValueOnce(new Error("offline")); await session.refresh(); expect(session.user).toBeNull(); expect(session.principalKey).toBe("teacher-a:teacher"); expect(session.workspaceEpoch).toBe(key);
    await expect(session.authorizedRequest("/teacher/classes/a", { method: "PATCH", body: {} })).rejects.toThrow();
    fetchMock.mockResolvedValueOnce(response(auth("teacher-b"))); await session.refresh(); expect(session.workspaceEpoch).toBeGreaterThan(key); expect(session.user?.id).toBe("teacher-b");
  });
  it("PATCH原样携带微秒时间及CSRF，409不重发、不修改本地基线", async () => {
    const { api } = await ready();
    const error = { error: { code: "UPDATE_CONFLICT", message: "conflict", currentUpdatedAt: "2026-11-10T06:00:01.654321Z" }, traceId: "trace" };
    fetchMock.mockResolvedValueOnce(response(error, 409));
    await expect(api.renameClass("class-a", "新班名", timestamp)).rejects.toMatchObject({ code: "UPDATE_CONFLICT", currentUpdatedAt: error.error.currentUpdatedAt });
    const [path, options] = fetchMock.mock.calls[1]!;
    expect(path).toBe("/api/v1/teacher/classes/class-a"); expect(options.method).toBe("PATCH");
    expect(options.headers.get("X-CSRF-Token")).toBe("t".repeat(43));
    expect(JSON.parse(options.body)).toEqual({ name: "新班名", expectedUpdatedAt: timestamp });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
  it("新建与重置只发送输入密码，不附带确认值或账号接管字段", async () => {
    const { api } = await ready(); fetchMock.mockImplementation(() => Promise.resolve(response({})));
    const password = "  密码原文包含空格与足够多的字符  ";
    await api.createStudent("source", { name: "学生", identityNumber: "0001", loginName: "student-test", initialPassword: password });
    await api.resetPassword("source", "student", password);
    expect(JSON.parse(fetchMock.mock.calls[1]![1].body)).toEqual({ name: "学生", identityNumber: "0001", loginName: "student-test", initialPassword: password });
    expect(JSON.parse(fetchMock.mock.calls[2]![1].body)).toEqual({ newPassword: password });
  });
  it("转班与跨年续班使用不同路径并绑定原关系，不通过编辑classId改归属", async () => {
    const { api } = await ready(); fetchMock.mockImplementation(() => Promise.resolve(response({})));
    await api.transfer("source", "student", "membership-old", "target");
    await api.continueStudent("future", "student", "membership-old");
    await api.leave("source", "student", "membership-old");
    expect(fetchMock.mock.calls.slice(1).map(([path]) => path)).toEqual(["/api/v1/teacher/classes/source/students/student/transfer", "/api/v1/teacher/classes/future/students/join", "/api/v1/teacher/classes/source/students/student/leave"]);
    expect(fetchMock.mock.calls.slice(1).map(([, init]) => JSON.parse(init.body))).toEqual([{ sourceMembershipId: "membership-old", targetClassId: "target" }, { studentId: "student", sourceMembershipId: "membership-old" }, { sourceMembershipId: "membership-old" }]);
  });
  it("整体任教配置只传teacherId与学科，保留读取时的班级基线", async () => {
    const { api } = await ready(); fetchMock.mockImplementation(() => Promise.resolve(response({})));
    await api.saveTeachers("class", [{ teacherId: "teacher-b", subject: "科学" }], timestamp);
    expect(JSON.parse(fetchMock.mock.calls[1]![1].body)).toEqual({ teachers: [{ teacherId: "teacher-b", subject: "科学" }], expectedUpdatedAt: timestamp });
  });
});
describe("名单表单约束", () => {
  it("学年连续、年级班号有界，账号和学号按契约校验", () => {
    expect(validateClass({ name: "一班", schoolYear: "2026-2028", gradeLevel: 5, classNumber: 1 })).not.toBe("");
    expect(validateClass({ name: "一班", schoolYear: "2026-2027", gradeLevel: 5, classNumber: 1 })).toBe("");
    expect(validateStudent({ name: "学生", loginName: " student", identityNumber: "001" })).not.toBe("");
    expect(validateStudent({ name: "学生", loginName: "student", identityNumber: "00001" })).toBe("");
  });
  it("密码按Unicode字符数计算且不trim；确认值只在前端校验", () => {
    const value = "  " + "🔬".repeat(11) + "  ";
    expect(validatePassword(value, value)).toBe("");
    expect(validatePassword(value.trim(), value.trim())).not.toBe("");
    expect(validatePassword(value, value + "x")).toContain("不一致");
  });
  it("续班选中旧学年目标后改查询学年不能提交；转班与续班各有学年边界", () => {
    const source = { id: "source", schoolYear: "2026-2027" };
    const target = { id: "target", name: "目标", schoolYear: "2027-2028", gradeLevel: 6, classNumber: 1, managedBy: "teacher", status: "active" as const, studentCount: 0, eligibleStudentCount: 0, updatedAt: timestamp, allowedActions: [] };
    expect(validateMoveTarget(source, target, "2027-2028", "join", "teacher")).toBe("");
    expect(validateMoveTarget(source, target, "2028-2029", "join", "teacher")).toContain("符合目标学年");
    expect(validateMoveTarget(source, target, "2027-2028", "transfer", "teacher")).not.toBe("");
    expect(validateMoveTarget(source, { ...target, managedBy: "other" }, "2027-2028", "join", "teacher")).not.toBe("");
    expect(validateMoveTarget(source, { ...target, schoolYear: "2026-2027" }, "2026-2027", "transfer", "teacher")).toBe("");
  });
});
