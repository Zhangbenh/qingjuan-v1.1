import { beforeEach, afterEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { LiveApiError } from "../src/live/http";
import { useLiveSession } from "../src/live/session";
import { useRosterApi } from "../src/live/roster/api";
import {
  canConfirmRollover,
  confirmRolloverText,
  operationSummary,
  rolloverErrorMessage,
  rolloverResultText,
  targetActionLabel,
  undoButtonState,
  type RolloverOperation,
  type RolloverPreview,
  type RolloverResult,
} from "../src/live/roster/rollover";

const timestamp = "2026-11-10T06:00:00.123456Z";
const auth = () => ({
  authenticated: true,
  user: { id: "teacher-a", name: "教师", loginName: "teacher", role: "teacher", status: "active", isAdmin: true, updatedAt: timestamp, identityNumber: null, currentClass: null },
  csrfToken: "t".repeat(43),
  serverTime: timestamp,
  session: { authenticatedAt: timestamp, lastSeenAt: timestamp, idleExpiresAt: timestamp, absoluteExpiresAt: timestamp },
});
const response = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status });
let fetchMock: ReturnType<typeof vi.fn>;
beforeEach(() => { setActivePinia(createPinia()); fetchMock = vi.fn(); vi.stubGlobal("fetch", fetchMock); });
afterEach(() => vi.unstubAllGlobals());
async function ready() {
  const session = useLiveSession();
  fetchMock.mockResolvedValueOnce(response(auth()));
  await session.refresh();
  return useRosterApi();
}

const summary = {
  promotedClasses: 2,
  graduatedClasses: 1,
  createdClasses: 2,
  reusedClasses: 0,
  archivedClasses: 3,
  movingStudents: 3,
  membershipsEnded: 6,
  accountsDisabled: 2,
  skipped: 3,
};
const preview: RolloverPreview = {
  sourceYear: "2031-2032",
  targetYear: "2032-2033",
  previewToken: "a".repeat(64),
  nothingChanged: true,
  ambiguous: true,
  note: "本次处理学年 2031-2032，目标学年 2032-2033。尚未写入任何数据。",
  promotions: [{
    sourceClassId: "class-501",
    sourceName: "501",
    sourceGradeLevel: 5,
    sourceClassNumber: 1,
    schoolYear: "2031-2032",
    studentCount: 2,
    movingCount: 2,
    targetClassId: null,
    targetName: "601",
    targetGradeLevel: 6,
    targetClassNumber: 1,
    targetYear: "2032-2033",
    targetAction: "create",
  }],
  graduations: [],
  exceptions: [],
  blocking: false,
  blockingReasons: [],
  taskWarnings: [],
  summary,
  confirmAllowed: true,
  confirmBlockReason: null,
};

function operation(patch: Partial<RolloverOperation> = {}): RolloverOperation {
  return {
    id: "op-1",
    createdAt: timestamp,
    actorId: "teacher-a",
    actorName: "验证教师甲",
    sourceYear: "2031-2032",
    targetYear: "2032-2033",
    summary,
    status: "applied",
    undo: { allowed: true, reason: null },
    ...patch,
  };
}

describe("升年级预览文案与确认条件", () => {
  it("预览明确尚未写入，确认文案带上班级和学生数量", () => {
    expect(preview.nothingChanged).toBe(true);
    expect(preview.note).toContain("尚未写入任何数据");
    expect(confirmRolloverText(preview)).toContain("升年级 2 个班");
    expect(confirmRolloverText(preview)).toContain("毕业 1 个班");
    expect(confirmRolloverText(preview)).toContain("移动 3 名学生");
    expect(confirmRolloverText(preview)).toContain("尚未写入任何数据");
    expect(canConfirmRollover(preview)).toBe(true);
    expect(targetActionLabel("create")).toBe("新建");
    expect(targetActionLabel("reuse")).toBe("沿用已有班级");
    expect(targetActionLabel("blocked")).toBe("不能沿用");
  });
  it("未结束任务只警告，不阻止确认", () => {
    const warned: RolloverPreview = {
      ...preview,
      taskWarnings: [{
        classId: "class-601",
        className: "601",
        gradeLevel: 6,
        kind: "graduate_open_tasks",
        openTaskCount: 1,
        message: "「601」还有 1 个未结束的任务：毕业未交。这不阻止升年级。毕业后仍在班的学生账号会停用，停用后不能再完成这些任务。",
        tasks: [{ taskId: "task-1", title: "毕业未交", unsubmittedCount: 2 }],
      }],
    };
    expect(canConfirmRollover(warned)).toBe(true);
    expect(warned.taskWarnings[0]!.message).toContain("还有 1 个未结束的任务");
    expect(warned.taskWarnings[0]!.message).toContain("停用");
  });
  it("有阻断原因或没有可处理班级时不能确认", () => {
    expect(canConfirmRollover({ ...preview, blocking: true, blockingReasons: ["目标班已归档"] })).toBe(false);
    expect(canConfirmRollover({ ...preview, summary: { ...summary, promotedClasses: 0, graduatedClasses: 0 } })).toBe(false);
  });
  it("窗口外或学年不符时不能确认，并带上原因", () => {
    const outside: RolloverPreview = {
      ...preview,
      confirmAllowed: false,
      confirmBlockReason: "升年级只能在每年 7 月 1 日至 9 月 30 日确认。",
    };
    const mismatch: RolloverPreview = {
      ...preview,
      confirmAllowed: false,
      confirmBlockReason: "当前是2031年，只能把刚结束的学年 2030-2031 升到 2031-2032。来源学年 2031-2032 不符合。",
    };
    expect(canConfirmRollover(outside)).toBe(false);
    expect(outside.confirmBlockReason).toContain("7 月 1 日");
    expect(canConfirmRollover(mismatch)).toBe(false);
    expect(mismatch.confirmBlockReason).toContain("2030-2031");
  });
  it("结果文案说明已经写入", () => {
    const result: RolloverResult = { operationId: "op-1", sourceYear: "2031-2032", targetYear: "2032-2033", summary, nothingChanged: false };
    expect(rolloverResultText(result)).toContain("已完成");
    expect(rolloverResultText(result)).toContain("停用 2 个毕业账号");
  });
});

describe("升年级撤回按钮", () => {
  it("未变化的记录可以撤回", () => {
    expect(undoButtonState(operation())).toEqual({ enabled: true, reason: "" });
    expect(operationSummary(operation())).toContain("2031-2032 → 2032-2033");
  });
  it("已撤回、超期、新班有任务或事后改动时显示原因并禁用", () => {
    expect(undoButtonState(operation({ status: "undone", undo: { allowed: false, reason: "已经撤回。" } }))).toEqual({ enabled: false, reason: "已经撤回。" });
    expect(undoButtonState(operation({ undo: { allowed: false, reason: "已超过30天，无法一键撤回。" } })).reason).toContain("30天");
    expect(undoButtonState(operation({ undo: { allowed: false, reason: "新班已有任务，无法一键撤回，请联系管理员用备份恢复" } })).enabled).toBe(false);
    expect(undoButtonState(operation({ undo: { allowed: false, reason: "升年级之后又有名单或班级变更，无法一键撤回。" } })).reason).toContain("名单或班级变更");
  });
});

describe("升年级接口", () => {
  it("预览用 GET，确认只提交预览令牌", async () => {
    const api = await ready();
    fetchMock.mockResolvedValueOnce(response(preview));
    await expect(api.previewRollover()).resolves.toMatchObject({ nothingChanged: true, sourceYear: "2031-2032" });
    fetchMock.mockResolvedValueOnce(response({ operationId: "op-1", sourceYear: "2031-2032", targetYear: "2032-2033", summary, nothingChanged: false }));
    await api.confirmRollover("a".repeat(64));
    expect(fetchMock.mock.calls[1]![0]).toBe("/api/v1/teacher/classes/rollover/preview");
    expect(fetchMock.mock.calls[1]![1].method).toBe("GET");
    expect(fetchMock.mock.calls[2]![0]).toBe("/api/v1/teacher/classes/rollover");
    expect(fetchMock.mock.calls[2]![1].method).toBe("POST");
    expect(JSON.parse(fetchMock.mock.calls[2]![1].body)).toEqual({ previewToken: "a".repeat(64) });
  });
  it("撤回不发送请求体", async () => {
    const api = await ready();
    fetchMock.mockResolvedValueOnce(response({ operationId: "op-1", undoOperationId: "undo-1", sourceYear: "2031-2032", targetYear: "2032-2033", summary }));
    await api.undoRollover("op-1");
    const init = fetchMock.mock.calls[1]![1];
    expect(fetchMock.mock.calls[1]![0]).toBe("/api/v1/teacher/classes/rollover/operations/op-1/undo");
    expect(init.method).toBe("POST");
    expect(init.body).toBeUndefined();
    expect(init.headers.get("Content-Type")).toBeNull();
    expect(init.headers.get("X-CSRF-Token")).toBe("t".repeat(43));
  });
  it("冲突时优先显示字段中的中文原因", () => {
    const error = new LiveApiError(409, "STATE_CONFLICT", "当前状态不允许此操作，请重新读取资料。", "trace", [
      { field: "rollover", code: "blocked", message: "新班已有任务，无法一键撤回，请联系管理员用备份恢复" },
    ]);
    expect(rolloverErrorMessage(error)).toBe("新班已有任务，无法一键撤回，请联系管理员用备份恢复");
  });
});
