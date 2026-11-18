import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { effectScope, reactive, type EffectScope } from "vue";
import { LiveApiError, StaleSessionError } from "../src/live/http";

const ctx = vi.hoisted(() => ({ session: {} as any, create: vi.fn(), leave: undefined as (() => boolean) | undefined }));
vi.mock("../src/live/session", () => ({ useLiveSession: () => ctx.session }));
vi.mock("../src/live/question-imports/api", () => ({ useQuestionImportJobsApi: () => ({ create: ctx.create }) }));
vi.mock("vue-router", () => ({ onBeforeRouteLeave: (callback: () => boolean) => { ctx.leave = callback; } }));

import { useQuestionImport } from "../src/live/questions/import-flow";

const teacher = { id: "teacher-1", role: "teacher" };
const bookId = "book-1";
const result = (replayed = false) => ({ job: { id: "job-1" }, replayed, createdQuestionCount: replayed ? 0 : 1, createdMediaCount: 0 });

function pendingResult() {
  let resolve!: (value: ReturnType<typeof result>) => void;
  const promise = new Promise<ReturnType<typeof result>>((complete) => { resolve = complete; });
  return { promise, resolve };
}

let scope: EffectScope;
beforeEach(() => {
  vi.spyOn(console, "warn").mockImplementation(() => {});
  ctx.session = reactive({ user: teacher, principalKey: "teacher-1:teacher", workspaceEpoch: 1, checking: false, error: "" });
  ctx.create.mockReset().mockResolvedValue(result());
  scope = effectScope();
});
afterEach(() => { scope.stop(); vi.restoreAllMocks(); });

function setup(selected = true) {
  const openJob = vi.fn().mockResolvedValue(undefined);
  const flow = scope.run(() => useQuestionImport(openJob))!;
  const file = new File(["zip fixture"], "questions.zip");
  flow.open();
  if (selected) {
    flow.bookId.value = bookId;
    flow.select(file);
  }
  return { flow, file, openJob };
}

describe("版本3题库导入", () => {
  it("必须选择册书，成功后保留批次并进入校对", async () => {
    const { flow, file, openJob } = setup(false);
    flow.select(file);
    await flow.submit();
    expect(ctx.create).not.toHaveBeenCalled();
    expect(flow.error.value).toContain("册书");

    flow.bookId.value = bookId;
    await flow.submit();
    await flow.submit();
    expect(ctx.create).toHaveBeenCalledExactlyOnceWith(file, bookId);
    expect(openJob).toHaveBeenCalledExactlyOnceWith("job-1");
    expect(flow.state.value).toBe("success");
    expect(flow.matchingResult.value).toEqual(result());
  });

  it("双击只有一个请求，处理中禁止关闭或路由离开", async () => {
    const { flow } = setup();
    const pending = pendingResult();
    ctx.create.mockReturnValue(pending.promise);
    const request = flow.submit();
    await flow.submit();
    flow.close();
    expect(flow.visible.value).toBe(true);
    expect(ctx.leave!()).toBe(false);
    expect(ctx.create).toHaveBeenCalledTimes(1);

    pending.resolve(result());
    await request;
    expect(ctx.leave!()).toBe(true);
  });

  it("已保存批次在导航失败后仍可打开，不重发上传", async () => {
    const { flow, openJob } = setup();
    openJob.mockRejectedValueOnce(new Error("navigation failed"));
    await flow.submit();
    await flow.submit();
    expect(flow.state.value).toBe("success");
    expect(flow.matchingResult.value?.job.id).toBe("job-1");
    expect(flow.navigationError.value).toContain("进入批次校对");
    expect(ctx.create).toHaveBeenCalledTimes(1);
  });

  it("展示版本字段错误，保留原文件并允许更换", async () => {
    const { flow, file, openJob } = setup();
    const fields = [{ field: "version", code: "unsupported_version", message: "版本2导入已停用，请使用版本3导入包" }];
    ctx.create.mockRejectedValueOnce(new LiveApiError(422, "INVALID_IMPORT_PACKAGE", "版本不受支持", undefined, fields));
    await flow.submit();
    expect(flow.state.value).toBe("failed");
    expect(flow.rawFile.value).toBe(file);
    expect(flow.fieldErrors.value).toEqual(fields);
    expect(openJob).not.toHaveBeenCalled();

    flow.reset();
    expect(flow.select(new File(["new"], "new.zip"))).toBe(true);
    expect(flow.fieldErrors.value).toEqual([]);
  });

  it.each([
    new LiveApiError(0, "NETWORK_ERROR", "lost"),
    new LiveApiError(503, "DEPENDENCY_UNAVAILABLE", "unknown"),
    new LiveApiError(200, "INVALID_RESPONSE", "incomplete"),
    new StaleSessionError(),
  ])("结果未知时仅主动重试原File与册书：%s", async (failure) => {
    const { flow, file, openJob } = setup();
    ctx.create.mockRejectedValueOnce(failure);
    await flow.submit();
    expect(flow.state.value).toBe("unknown");
    expect(flow.matchingResult.value).toBeNull();
    expect(openJob).not.toHaveBeenCalled();
    expect(ctx.create).toHaveBeenCalledTimes(1);

    flow.reset();
    expect(flow.select(new File(["other"], "other.zip"))).toBe(false);
    expect(flow.rawFile.value).toBe(file);

    flow.bookId.value = "book-2";
    ctx.create.mockResolvedValueOnce(result(true));
    await flow.submit();
    expect(ctx.create).toHaveBeenNthCalledWith(2, file, bookId);
    expect(flow.matchingResult.value?.replayed).toBe(true);
  });

  it("原生选包返回遇到同一账号聚焦核验，保留文件和册书，核验后才提交", async () => {
    const { flow, file } = setup(false);
    flow.bookId.value = bookId;
    const picker = flow.beginSelection();
    expect(picker).not.toBeNull();

    ctx.session.checking = true;
    ctx.session.user = null;
    expect(flow.select(file, picker)).toBe(true);
    expect(flow.rawFile.value).toBe(file);
    await flow.submit();
    expect(ctx.create).not.toHaveBeenCalled();

    ctx.session.user = teacher;
    ctx.session.checking = false;
    await flow.submit();
    expect(ctx.create).toHaveBeenCalledExactlyOnceWith(file, bookId);
  });

  it("原生选包返回遇到核验连接失败，保留文件并暂停请求", async () => {
    const { flow, file } = setup(false);
    const picker = flow.beginSelection();
    flow.bookId.value = bookId;
    ctx.session.user = null;
    ctx.session.error = "连接失败";
    expect(flow.select(file, picker)).toBe(true);
    await flow.submit();
    expect(ctx.create).not.toHaveBeenCalled();
    expect(flow.rawFile.value).toBe(file);
  });

  it.each([teacher, { id: "teacher-2", role: "teacher" }])("退出然后登录时旧选框作用域失效：$id", (identity) => {
    const { flow, file } = setup(false);
    const picker = flow.beginSelection();
    ctx.session.principalKey = null;
    ctx.session.workspaceEpoch++;
    ctx.session.user = null;
    ctx.session.principalKey = identity.id + ":teacher";
    ctx.session.workspaceEpoch++;
    ctx.session.user = identity;

    flow.open();
    expect(flow.select(file, picker)).toBe(false);
    expect(flow.rawFile.value).toBeNull();
  });

  it("换人清空文件与册书，迟到结果不能填入新身份或导航", async () => {
    const { flow, openJob } = setup();
    const pending = pendingResult();
    ctx.create.mockReturnValue(pending.promise);
    const request = flow.submit();
    ctx.session.principalKey = "teacher-2:teacher";
    ctx.session.workspaceEpoch++;
    ctx.session.user = { id: "teacher-2", role: "teacher" };

    expect(flow.visible.value).toBe(false);
    expect(flow.rawFile.value).toBeNull();
    expect(flow.bookId.value).toBe("");
    pending.resolve(result());
    await request;
    expect(flow.matchingResult.value).toBeNull();
    expect(flow.state.value).toBe("empty");
    expect(openJob).not.toHaveBeenCalled();
  });
});
