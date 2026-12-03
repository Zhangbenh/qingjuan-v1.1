import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { effectScope, nextTick, reactive, shallowRef, type EffectScope } from "vue";
import type { ImportJob } from "../src/live/question-imports/types";
import type { QuestionDetail } from "../src/live/questions/types";
import { LiveApiError } from "../src/live/http";
const ctx = vi.hoisted(() => ({ session: {} as any, api: {} as any, guard: {} as any, routeUpdate: undefined as any, confirm: vi.fn(), validateImage: vi.fn() }));
vi.mock("../src/live/session", () => ({ useLiveSession: () => ctx.session }));
vi.mock("../src/live/questions/api", () => ({ useQuestionApi: () => ctx.api }));
vi.mock("../src/live/roster/draft-guard", () => ({ useDraftGuard: (dirty: any, saving: any, save: any, discard: any) => { ctx.guard = { dirty, saving, save, discard }; return { visible: { value: false }, allow: vi.fn().mockResolvedValue(true), settle: vi.fn() }; } }));
vi.mock("vue-router", () => ({ onBeforeRouteUpdate: (callback: any) => { ctx.routeUpdate = callback; } }));
vi.mock("element-plus", () => ({ ElMessageBox: { confirm: ctx.confirm } }));
vi.mock("../src/live/questions/image-validation", () => ({ validateImageFile: ctx.validateImage }));
import { useImportReview } from "../src/live/question-imports/review-flow";
import { freshReviewSuggestions, reviewAnswerText, reviewImageCount, reviewSelectionStale } from "../src/live/question-imports/review-model";
const id = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const time = (n: number) => `2026-11-17T10:00:00.00000${n}Z`;
const clone = <T>(value: T): T => JSON.parse(JSON.stringify(value));
function deferred<T>() { let resolve!: (value: T) => void; const promise = new Promise<T>((yes) => { resolve = yes; }); return { promise, resolve }; }
function question(n = 1): QuestionDetail {
  return { id: id(n), status: "draft", createdBy: id(90), createdAt: time(1), updatedAt: time(1), allowedActions: ["read", "edit", "activate", "delete"], defaultScore: 2,
    content: { questionType: "single", subject: "科学", stem: [{ type: "text", text: `观察实验${n}` }], options: [{ id: "A", content: [{ type: "text", text: "选项甲" }] }, { id: "B", content: [{ type: "text", text: "选项乙" }] }], blankCount: 0, referenceAnswer: "A", rubric: "选择A得2分", knowledgePointIds: [] },
    importMatching: { jobId: id(80), bookId: id(81), importKey: `q${n}`, sourceNumber: String(n), runId: id(82), basedOnUpdatedAt: time(1), status: "matched", suggestions: [{ knowledgePointId: id(71), path: ["五年级上册", "验证单元", "验证课", "观察"], reason: "考查观察", evidence: "观察实验", autoFillEligible: true }], warnings: [], error: null, stale: false, matchingAvailable: true } };
}
function batch(n = 1): ImportJob {
  return { id: id(80), packageId: id(83), bookId: id(81), book: { id: id(81), name: "五年级上册", subject: "科学", gradeLevel: 5, volume: "上册" }, status: "running", runId: id(82), runKind: "initial", questionCount: n, mediaCount: 0, matchedCount: n, failedCount: 0, draftCount: n, activeCount: 0, discardedCount: 0, createdAt: time(1), updatedAt: time(1), error: null, matchingAvailable: true, model: "test", promptVersion: "test", items: Array.from({ length: n }, (_, i) => ({ id: id(100 + i), importKey: `q${i + 1}`, sourceNumber: String(i + 1), questionId: id(i + 1), questionStatus: "draft", status: "matched", runId: id(82), basedOnUpdatedAt: time(1), suggestions: question(i + 1).importMatching!.suggestions, warnings: [], error: null, usage: {}, attemptCount: 1 })) };
}
let scope: EffectScope, stored: Map<string, QuestionDetail>;
beforeEach(() => {
  vi.spyOn(console, "warn").mockImplementation(() => {});
  ctx.confirm.mockReset().mockResolvedValue(true); ctx.validateImage.mockReset().mockResolvedValue({ mimeType: "image/png", width: 10, height: 10 });
  vi.spyOn(URL, "createObjectURL").mockImplementation(() => "blob:review-test"); vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
  ctx.session = reactive({ user: { id: id(90), role: "teacher" }, principalKey: `${id(90)}:teacher`, workspaceEpoch: 1, scopeEpoch: 1, checking: false, error: "" });
  stored = new Map(Array.from({ length: 8 }, (_, i) => [id(i + 1), question(i + 1)]));
  ctx.api = {
    get: vi.fn(async (qid: string) => clone(stored.get(qid)!)),
    update: vi.fn(async (qid: string, body: any) => { const q = clone(stored.get(qid)!); q.content = clone(body.content); q.defaultScore = body.defaultScore; q.updatedAt = time(2); q.importMatching!.stale = true; stored.set(qid, q); return clone(q); }),
    status: vi.fn(async (qid: string) => { const q = clone(stored.get(qid)!) as any; q.status = "active"; q.updatedAt = time(3); q.allowedActions = ["read", "edit", "archive"]; stored.set(qid, q); return clone(q); }),
    upload: vi.fn(async (file: File) => ({ mediaId: id(60), originalName: file.name, mimeType: file.type, sizeBytes: file.size, contentUrl: `/api/v1/media/${id(60)}/content`, createdAt: time(2) })),
  };
  scope = effectScope();
});
afterEach(() => { scope.stop(); vi.restoreAllMocks(); });
async function flush() { for (let i = 0; i < 10; i++) { await nextTick(); await Promise.resolve(); } }
async function use(n = 1, onSaved?: () => Promise<unknown>) { const job = shallowRef<ImportJob | null>(batch(n)); const flow = scope.run(() => useImportReview(job, { onSaved }))!; await flush(); return { job, flow }; }

describe("导入批次逐题汇总审核", () => {
  it.each(["含配图", "有疑点", "旧建议", "明确待核对"])("%s的建议可主动采用，保持表单知识点为空直到操作", async (mode) => {
    const question = stored.get(id(1))!;
    const matching = question.importMatching!;
    if (mode === "含配图") question.content.options[0]!.content.push({ type: "image", mediaId: id(60) });
    if (mode === "有疑点") matching.warnings = ["相邻知识点难区分"];
    if (mode === "旧建议") delete matching.suggestions[0]!.autoFillEligible;
    if (mode === "明确待核对") matching.suggestions[0]!.autoFillEligible = false;
    const { flow } = await use();
    const row = flow.rows.value[0]!;
    expect(row.selectedIds).toEqual([]);
    expect(row.form!.content.knowledgePointIds).toEqual([]);
    expect(row.dirty).toBe(false);
    expect(await flow.confirm("q1")).toBe(false);
    expect(ctx.api.update).not.toHaveBeenCalled();
    expect(flow.applySuggested("q1")).toBe(true);
    expect(row.form!.content.knowledgePointIds).toEqual([id(71)]);
    expect(row.dirty).toBe(true);
    expect(ctx.api.update).not.toHaveBeenCalled();
  });
  it("批次疑点更新不保留无人采用的默认预填，也不改变老师已保存的点", async () => {
    stored.get(id(2))!.content.knowledgePointIds = [id(72)];
    const { flow, job } = await use(2);
    const [first, second] = flow.rows.value;
    expect(first!.selectedIds).toEqual([id(71)]);
    expect(second!.selectedIds).toEqual([id(72)]);
    const next = clone(job.value!);
    next.items[0]!.warnings = ["本轮建议需要核对"];
    job.value = next; await flush();
    expect(first!.selectedIds).toEqual([]);
    expect(second!.selectedIds).toEqual([id(72)]);
  });
  it("最多4个详情请求并发，稳定poll不重复读取，元信息变化只重读对应题", async () => {
    const pending = Array.from({ length: 6 }, () => deferred<QuestionDetail>()); let current = 0, peak = 0;
    ctx.api.get.mockImplementation((qid: string) => { current++; peak = Math.max(peak, current); return pending[Number(qid.slice(-2)) - 1]!.promise.finally(() => { current--; }); });
    const job = shallowRef<ImportJob | null>(batch(6)); const flow = scope.run(() => useImportReview(job))!;
    expect(ctx.api.get).toHaveBeenCalledTimes(4); pending.slice(0, 4).forEach((p, i) => p.resolve(question(i + 1))); await flush();
    expect(ctx.api.get).toHaveBeenCalledTimes(6); pending[4]!.resolve(question(5)); pending[5]!.resolve(question(6)); await flush(); expect(peak).toBe(4);
    job.value = { ...clone(job.value!), updatedAt: time(2) }; await flush(); expect(ctx.api.get).toHaveBeenCalledTimes(6);
    ctx.api.get.mockImplementation(async (qid: string) => clone(stored.get(qid)!)); const next = clone(job.value!); next.items[1]!.warnings = ["新疑点"]; job.value = next; await flush(); expect(ctx.api.get).toHaveBeenCalledTimes(7); expect(flow.rows.value).toHaveLength(6);
  });
  it("其他题仍在匹配时，本题可明确采用再确认，A09成功后A10绑定新令牌", async () => {
    const { flow } = await use(2); expect(flow.applySuggested("q1")).toBe(true);
    const first = flow.confirm("q1"), duplicate = flow.confirm("q1"); expect(await duplicate).toBe(false); expect(await first).toBe(true);
    expect(ctx.api.update).toHaveBeenCalledTimes(1); const args = ctx.api.update.mock.calls[0]!; expect(args[2]).toBe(time(1)); expect(args[1].knowledgeMatchingReview).toEqual({ runId: id(82), basedOnUpdatedAt: time(1) }); expect(args[1].content).not.toHaveProperty("knowledgeGroups");
    expect(ctx.api.status).toHaveBeenCalledExactlyOnceWith(id(1), "active", time(2)); expect(flow.rows.value[0]!.detail?.status).toBe("active"); expect(flow.dirty.value).toBe(false);
  });
  it("A09错误状态或缺少编辑令牌不能假报保存成功", async () => {
    const { flow } = await use(); flow.selectManual("q1", [id(71)]);
    ctx.api.update.mockResolvedValueOnce({ ...question(), status: "active", updatedAt: "" });
    expect(await flow.confirm("q1")).toBe(false); expect(flow.rows.value[0]!.uncertain).toBe(true); expect(flow.rows.value[0]!.selectedIds).toEqual([id(71)]); expect(ctx.api.status).not.toHaveBeenCalled();
  });
  it("A10返回草稿不能假报已确认，只能读取核对", async () => {
    const { flow } = await use(); flow.selectManual("q1", [id(71)]); ctx.api.status.mockImplementationOnce(async (qid: string) => clone(stored.get(qid)!));
    expect(await flow.confirm("q1")).toBe(false); expect(flow.rows.value[0]!.uncertain).toBe(true); expect(flow.rows.value[0]!.detail?.status).toBe("draft"); expect(flow.rows.value[0]!.notice).not.toContain("已确认为可用");
  });
  it("A09提交后响应丢失，核对已存草稿再确认不会重复PUT", async () => {
    const { flow } = await use(); flow.selectManual("q1", [id(71)]);
    ctx.api.update.mockImplementationOnce(async (qid: string, body: any) => { const q = stored.get(qid)!; q.content = clone(body.content); q.updatedAt = time(2); q.importMatching!.stale = true; throw new LiveApiError(0, "NETWORK_ERROR", "lost"); });
    expect(await flow.confirm("q1")).toBe(false); expect(flow.rows.value[0]!.uncertain).toBe(true); expect(await flow.reconcile("q1")).toBe(true);
    expect(flow.rows.value[0]!.detail?.updatedAt).toBe(time(2)); expect(flow.rows.value[0]!.dirty).toBe(false); expect(await flow.confirm("q1")).toBe(true); expect(ctx.api.update).toHaveBeenCalledTimes(1); expect(ctx.api.status).toHaveBeenCalledTimes(1);
  });
  it("poll更新AI建议不覆盖教师未保存的手选", async () => {
    const { flow, job } = await use(); flow.selectManual("q1", [id(72)]);
    const q = stored.get(id(1))!; q.importMatching!.warnings = ["新疑点"]; const next = clone(job.value!); next.items[0]!.warnings = ["新疑点"]; job.value = next; await flush();
    expect(flow.rows.value[0]!.selectedIds).toEqual([id(72)]); expect(flow.rows.value[0]!.selectionMode).toBe("manual"); expect(flow.dirty.value).toBe(true);
  });
  it("服务器版本变化保留选择及旧令牌，不静默覆盖；显式放弃后重读", async () => {
    const { flow, job } = await use(); flow.selectManual("q1", [id(72)]);
    stored.get(id(1))!.updatedAt = time(4); const next = clone(job.value!); next.items[0]!.warnings = ["metadata"]; job.value = next; await flush();
    expect(flow.rows.value[0]!.selectedIds).toEqual([id(72)]); expect(flow.rows.value[0]!.detail?.updatedAt).toBe(time(1)); expect(flow.rows.value[0]!.conflict).toBe(true); expect(await flow.confirm("q1")).toBe(false);
    flow.discard("q1"); await flush(); expect(flow.rows.value[0]!.detail?.updatedAt).toBe(time(4)); expect(flow.rows.value[0]!.selectedIds).toEqual([]);
  });
  it("A09已保存但A10明确失败时保留最新草稿，下一次只重试确认", async () => {
    const { flow } = await use(); flow.selectManual("q1", [id(71)]); ctx.api.status.mockRejectedValueOnce(new LiveApiError(422, "INVALID_QUESTION", "请核对题面"));
    expect(await flow.confirm("q1")).toBe(false); expect(flow.rows.value[0]!.notice).toContain("已保存"); expect(flow.rows.value[0]!.error).toContain("知识点已保存"); expect(flow.rows.value[0]!.detail?.updatedAt).toBe(time(2));
    expect(await flow.confirm("q1")).toBe(true); expect(ctx.api.update).toHaveBeenCalledTimes(1); expect(ctx.api.status).toHaveBeenCalledTimes(2); expect(ctx.api.status.mock.calls[1]![2]).toBe(time(2));
  });
  it("确认响应丢失只GET核对，不能重复PATCH", async () => {
    const { flow } = await use(); flow.selectManual("q1", [id(71)]);
    ctx.api.status.mockImplementationOnce(async (qid: string) => { const q = stored.get(qid)! as any; q.status = "active"; q.updatedAt = time(3); throw new LiveApiError(0, "NETWORK_ERROR", "lost"); });
    expect(await flow.confirm("q1")).toBe(false); expect(flow.rows.value[0]!.uncertain).toBe(true); expect(await flow.confirm("q1")).toBe(false); expect(ctx.api.status).toHaveBeenCalledTimes(1);
    expect(await flow.reconcile("q1")).toBe(true); expect(flow.rows.value[0]!.detail?.status).toBe("active"); expect(flow.rows.value[0]!.uncertain).toBe(false); expect(ctx.api.status).toHaveBeenCalledTimes(1);
  });
  it("409保留输入并阻止直接换令牌重发", async () => {
    const { flow } = await use(); flow.selectManual("q1", [id(71)]); ctx.api.update.mockRejectedValueOnce(new LiveApiError(409, "UPDATE_CONFLICT", "冲突"));
    expect(await flow.confirm("q1")).toBe(false); expect(flow.rows.value[0]!.selectedIds).toEqual([id(71)]); expect(flow.rows.value[0]!.detail?.updatedAt).toBe(time(1)); expect(await flow.confirm("q1")).toBe(false); expect(ctx.api.update).toHaveBeenCalledTimes(1);
  });
  it("迟到详情不能进入其他身份或其他批次", async () => {
    const pending = deferred<QuestionDetail>(); ctx.api.get.mockReturnValue(pending.promise);
    const { flow, job } = await use(); ctx.session.principalKey = `${id(91)}:teacher`; ctx.session.workspaceEpoch++; await flush(); expect(flow.rows.value).toEqual([]);
    pending.resolve(question()); await flush(); expect(flow.rows.value).toEqual([]);
    const wrong = batch(); wrong.id = id(99); job.value = wrong; await flush(); expect(flow.rows.value[0]!.detail).toBeNull(); expect(flow.rows.value[0]!.error).toContain("不一致");
  });
  it("详情批次不匹配不得展示或保存", async () => {
    const wrong = question(); wrong.importMatching!.bookId = id(99); ctx.api.get.mockResolvedValue(wrong);
    const { flow } = await use(); expect(flow.rows.value[0]!.detail).toBeNull(); expect(flow.rows.value[0]!.error).toContain("不一致"); expect(await flow.confirm("q1")).toBe(false);
  });
  it("同用户聚焦保留本页选择，核验中暂停写；离页保存只写草稿不启用", async () => {
    const { flow } = await use(); flow.selectManual("q1", [id(71)]); ctx.session.user = null; ctx.session.checking = true; await flush(); expect(flow.rows.value[0]!.selectedIds).toEqual([id(71)]); expect(await flow.save("q1")).toBe(false);
    ctx.session.user = { id: id(90), role: "teacher" }; ctx.session.checking = false; ctx.session.scopeEpoch++; await flush(); expect(await ctx.guard.save()).toBe(true); expect(ctx.api.status).not.toHaveBeenCalled(); expect(flow.dirty.value).toBe(false);
  });
  it("过期AI建议不得采用，手工选择仍可确认；已确认题不显示过期阻断", async () => {
    stored.get(id(1))!.importMatching!.stale = true; const { flow } = await use(); expect(flow.applySuggested("q1")).toBe(false); flow.selectManual("q1", [id(71)]); expect(await flow.confirm("q1")).toBe(true);
    const row = flow.rows.value[0]!; expect(row.stale).toBe(false); expect(reviewSelectionStale(row.detail, row.item, null)).toBe(false);
  });
  it("批次统计刷新失败保留确认成功，不重发写入", async () => {
    const { flow } = await use(1, vi.fn().mockRejectedValue(new Error("read"))); flow.selectManual("q1", [id(71)]); expect(await flow.confirm("q1")).toBe(true); expect(flow.rows.value[0]!.notice).toContain("统计刷新失败"); expect(ctx.api.status).toHaveBeenCalledTimes(1);
  });
  it("展开编辑完整题面和答案，轮询不覆盖，确认一起保存且基线题目不提前变化", async () => {
    const { flow, job } = await use(); const row = flow.rows.value[0]!;
    row.form!.content.stem = [{ type: "text", text: "校对后的完整题干" }]; row.form!.content.options[1]!.content = [{ type: "text", text: "校对后的选项乙" }]; row.form!.content.referenceAnswer = "B"; row.form!.content.rubric = "选择B得3.25分"; flow.setScore("q1", "3.25");
    row.form!.content.knowledgePointIds = [id(72)];
    expect(row.selectedIds).toEqual([id(72)]); expect(row.selectionMode).toBe("manual"); expect(row.contentDirty).toBe(true); expect(row.detail!.content.referenceAnswer).toBe("A");
    const next = clone(job.value!); next.items[0]!.warnings = ["后台匹配完成"]; job.value = next; await flush();
    expect(row.form!.content.referenceAnswer).toBe("B"); expect(row.scoreInput).toBe("3.25");
    expect(await flow.confirm("q1")).toBe(true);
    const request = ctx.api.update.mock.calls[0]![1]; expect(request.defaultScore).toBe(3.25); expect(request.content.referenceAnswer).toBe("B"); expect(request.content.stem[0].text).toBe("校对后的完整题干"); expect(request.content.options[1].content[0].text).toBe("校对后的选项乙"); expect(request).not.toHaveProperty("knowledgeMatchingReview");
    expect(row.contentDirty).toBe(false); expect(row.detail!.status).toBe("active");
  });
  it("默认预填后更正题面，教师点击确认即按当前表单人工核对，不附旧建议令牌", async () => {
    const { flow } = await use(); const row = flow.rows.value[0]!;
    expect(row.form!.content.knowledgePointIds).toEqual([id(71)]); expect(row.form!.content.knowledgeGroups).toBeUndefined();
    row.form!.content.referenceAnswer = "B"; expect(row.stale).toBe(true); expect(flow.applySuggested("q1")).toBe(false); expect(ctx.api.update).not.toHaveBeenCalled();
    expect(row.selectedIds).toEqual([id(71)]); expect(await flow.confirm("q1")).toBe(true); expect(ctx.api.update.mock.calls[0]![1]).not.toHaveProperty("knowledgeMatchingReview");
  });
  it("未选知识点时改题面不能自动采用旧建议，必须由教师重新选择", async () => {
    stored.get(id(1))!.importMatching!.stale = true; const { flow } = await use(); const row = flow.rows.value[0]!; row.form!.content.rubric = "新的评分说明";
    expect(flow.applySuggested("q1")).toBe(false); expect(flow.markManual("q1")).toBe(false); expect(await flow.confirm("q1")).toBe(false);
    flow.selectManual("q1", [id(71)]); expect(await flow.confirm("q1")).toBe(true);
  });
  it("新鲜建议默认预填但不算人工修改，离页无保存，唯一确认仍先A09再A10", async () => {
    const { flow } = await use(); const row = flow.rows.value[0]!;
    expect(row.selectedIds).toEqual([id(71)]); expect(row.selectionMode).toBe("suggestion"); expect(row.dirty).toBe(false); expect(flow.dirty.value).toBe(false); expect(ctx.guard.dirty.value).toBe(false);
    expect(await ctx.guard.save()).toBe(true); expect(ctx.api.update).not.toHaveBeenCalled();
    expect(await flow.confirm("q1")).toBe(true); expect(ctx.api.update).toHaveBeenCalledTimes(1); expect(ctx.api.update.mock.calls[0]![1].knowledgeMatchingReview).toEqual({ runId: id(82), basedOnUpdatedAt: time(1) }); expect(ctx.api.status).toHaveBeenCalledExactlyOnceWith(id(1), "active", time(2));
  });
  it("未触碰默认项可跟随新一轮，教师主动清空后轮询不能补回", async () => {
    const { flow, job } = await use(); const row = flow.rows.value[0]!;
    const q = stored.get(id(1))!; q.importMatching!.runId = id(84); q.importMatching!.suggestions[0]!.knowledgePointId = id(72);
    const next = clone(job.value!); next.items[0]!.runId = id(84); next.items[0]!.suggestions = clone(q.importMatching!.suggestions); job.value = next; await flush();
    expect(row.selectedIds).toEqual([id(72)]); expect(row.dirty).toBe(false);
    flow.selectManual("q1", []); expect(row.form!.content.knowledgePointIds).toEqual([]); expect(row.dirty).toBe(false);
    const poll = clone(job.value!); poll.items[0]!.warnings = ["后台新增疑点"]; job.value = poll; await flush(); expect(row.selectedIds).toEqual([]); expect(row.selectionMode).toBe("manual"); expect(await flow.confirm("q1")).toBe(false); expect(ctx.api.update).not.toHaveBeenCalled();
  });
  it("默认建议确认结果未知时，后台轮询不会清除选择或恢复可写", async () => {
    const { flow, job } = await use(); const row = flow.rows.value[0]!; ctx.api.update.mockRejectedValueOnce(new LiveApiError(0, "NETWORK_ERROR", "lost"));
    expect(await flow.confirm("q1")).toBe(false); expect(row.uncertain).toBe(true); expect(row.dirty).toBe(false);
    const poll = clone(job.value!); poll.items[0]!.warnings = ["后台新增疑点"]; job.value = poll; await flush(); expect(row.selectedIds).toEqual([id(71)]); expect(row.uncertain).toBe(true); expect(await flow.confirm("q1")).toBe(false); expect(ctx.api.update).toHaveBeenCalledTimes(1);
    expect(await flow.reconcile("q1")).toBe(true); expect(row.uncertain).toBe(false); expect(row.selectedIds).toEqual([]);
    expect(await flow.confirm("q1")).toBe(false); expect(ctx.api.update).toHaveBeenCalledTimes(1);
    expect(flow.applySuggested("q1")).toBe(true); expect(await flow.confirm("q1")).toBe(true); expect(ctx.api.update).toHaveBeenCalledTimes(2);
  });
  it("题面更正后保存草稿也按教师当前表单写入，不依赖旧AI令牌", async () => {
    const { flow } = await use(); const row = flow.rows.value[0]!; row.form!.content.referenceAnswer = "B"; expect(await flow.save("q1")).toBe(true); expect(ctx.api.update.mock.calls[0]![1]).not.toHaveProperty("knowledgeMatchingReview"); expect(ctx.api.status).not.toHaveBeenCalled(); expect(row.detail!.status).toBe("draft");
  });
  it("未知保存结果即使知识点相同，也按完整答案与分值核对，不丢未保存更正", async () => {
    stored.get(id(1))!.content.knowledgePointIds = [id(71)]; const { flow } = await use(); const row = flow.rows.value[0]!;
    row.form!.content.referenceAnswer = "B"; flow.setScore("q1", "4.50"); ctx.api.update.mockRejectedValueOnce(new LiveApiError(0, "NETWORK_ERROR", "lost before commit"));
    expect(await flow.confirm("q1")).toBe(false); expect(row.uncertain).toBe(true); expect(await flow.reconcile("q1")).toBe(true);
    expect(row.form!.content.referenceAnswer).toBe("B"); expect(row.scoreInput).toBe("4.50"); expect(row.detail!.content.referenceAnswer).toBe("A"); expect(row.dirty).toBe(true); expect(row.uncertain).toBe(false);
    expect(await flow.confirm("q1")).toBe(true); expect(ctx.api.update).toHaveBeenCalledTimes(2); expect(stored.get(id(1))!.content.referenceAnswer).toBe("B");
  });
  it("完整题面提交后响应丢失，GET核对匹配后只确认，不重复整题保存", async () => {
    stored.get(id(1))!.content.knowledgePointIds = [id(71)]; const { flow } = await use(); const row = flow.rows.value[0]!; row.form!.content.referenceAnswer = "B"; flow.setScore("q1", "4.50");
    ctx.api.update.mockImplementationOnce(async (qid: string, body: any) => { const q = stored.get(qid)!; q.content = clone(body.content); q.defaultScore = body.defaultScore; q.updatedAt = time(2); throw new LiveApiError(0, "NETWORK_ERROR", "lost after commit"); });
    expect(await flow.confirm("q1")).toBe(false); expect(await flow.reconcile("q1")).toBe(true); expect(row.dirty).toBe(false); expect(row.form!.content.referenceAnswer).toBe("B"); expect(row.scoreInput).toBe("4.5");
    expect(await flow.confirm("q1")).toBe(true); expect(ctx.api.update).toHaveBeenCalledTimes(1); expect(ctx.api.status).toHaveBeenCalledExactlyOnceWith(id(1), "active", time(2));
  });
  it("保存结果未知后服务器另改答案，知识点相同也不能清空本地修改", async () => {
    stored.get(id(1))!.content.knowledgePointIds = [id(71)]; const { flow } = await use(); const row = flow.rows.value[0]!; row.form!.content.referenceAnswer = "B";
    ctx.api.update.mockRejectedValueOnce(new LiveApiError(0, "NETWORK_ERROR", "lost")); await flow.confirm("q1"); stored.get(id(1))!.updatedAt = time(4);
    expect(await flow.reconcile("q1")).toBe(false); expect(row.conflict).toBe(true); expect(row.form!.content.referenceAnswer).toBe("B"); expect(await flow.confirm("q1")).toBe(false);
  });
  it("分值按原始输入校验，小数过长不上传或写入；选项排序保留编号", async () => {
    const { flow } = await use(); const row = flow.rows.value[0]!; flow.selectManual("q1", [id(71)]); flow.setScore("q1", "2.001");
    expect(await flow.confirm("q1")).toBe(false); expect(row.error).toContain("两位小数"); expect(ctx.api.update).not.toHaveBeenCalled(); expect(ctx.api.upload).not.toHaveBeenCalled();
    flow.setScore("q1", "2.00"); flow.moveOption("q1", 0, 1); expect(row.form!.content.options.map((option) => option.id)).toEqual(["B", "A"]); expect(row.form!.content.referenceAnswer).toBe("A");
    flow.addOption("q1"); expect(row.form!.content.options[2]!.id).toBe("C"); await flow.removeOption("q1", 1); expect(row.form!.content.referenceAnswer).toBe("");
    await flow.changeType("q1", "blank"); await flow.changeBlankCount("q1", 25); flow.blankGroup("q1", 2); expect(row.form!.content.referenceAnswer).toHaveLength(25); expect(row.blankPage).toBe(2);
  });
  it("本页选图先上传再保存，整题明确失败后复用已上传图片编号", async () => {
    const { flow } = await use(); const row = flow.rows.value[0]!; flow.selectManual("q1", [id(71)]);
    const file = new File(["image"], "figure.png", { type: "image/png" }); await flow.addFiles("q1", row.form!.content.stem, [file]); expect(ctx.validateImage).toHaveBeenCalledWith(file); expect(Object.values(row.assets)[0]!.status).toBe("ready");
    ctx.api.update.mockRejectedValueOnce(new LiveApiError(422, "INVALID_QUESTION", "rejected")); expect(await flow.confirm("q1")).toBe(false); expect(ctx.api.upload).toHaveBeenCalledTimes(1); expect(Object.values(row.assets)[0]!.mediaId).toBe(id(60));
    expect(await flow.confirm("q1")).toBe(true); expect(ctx.api.upload).toHaveBeenCalledTimes(1); expect(ctx.api.update.mock.calls[1]![1].content.stem[1]).toEqual({ type: "image", mediaId: id(60) }); expect(row.assets).toEqual({}); expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:review-test");
  });
  it("文件选择窗口返回遇到同人登录核验仍接收本地图片，核验恢复前不上传", async () => {
    const { flow } = await use(); const row = flow.rows.value[0]!, blocks = row.form!.content.stem;
    ctx.session.user = null; ctx.session.checking = true; await flush();
    const file = new File(["image"], "picker.png", { type: "image/png" }); await flow.addFiles("q1", blocks, [file]);
    expect(ctx.validateImage).toHaveBeenCalledWith(file); expect(Object.values(row.assets)[0]!.status).toBe("ready"); expect(Object.values(row.assets)[0]!.file).toBe(file); expect(row.dirty).toBe(true);
    expect(await flow.confirm("q1")).toBe(false); expect(ctx.api.upload).not.toHaveBeenCalled(); expect(ctx.api.update).not.toHaveBeenCalled();
    ctx.session.user = { id: id(90), role: "teacher" }; ctx.session.checking = false; ctx.session.scopeEpoch++; await flush();
    expect(Object.values(row.assets)[0]!.file).toBe(file); expect(await flow.confirm("q1")).toBe(true); expect(ctx.api.upload).toHaveBeenCalledTimes(1);
  });
  it("换人后的旧选择窗口和同人已换表单的旧窗口结果均不接收", async () => {
    const { flow, job } = await use(); const oldBlocks = flow.rows.value[0]!.form!.content.stem;
    ctx.session.user = { id: id(91), role: "teacher" }; ctx.session.principalKey = `${id(91)}:teacher`; ctx.session.workspaceEpoch++;
    stored.get(id(1))!.createdBy = id(91); job.value = null; await flush(); job.value = batch(); await flush(); const current = flow.rows.value[0]!;
    const file = new File(["image"], "old-picker.png", { type: "image/png" }); await flow.addFiles("q1", oldBlocks, [file]); expect(ctx.validateImage).not.toHaveBeenCalled(); expect(current.assets).toEqual({});
    const replacedBlocks = current.form!.content.stem; flow.discard("q1"); await flush(); await flow.addFiles("q1", replacedBlocks, [file]); expect(ctx.validateImage).not.toHaveBeenCalled(); expect(current.assets).toEqual({});
  });
  it("本地图片验证尚未完成时换人，不向新身份追加预览或图片", async () => {
    const { flow } = await use(); const row = flow.rows.value[0]!, validation = deferred<any>(); ctx.validateImage.mockReturnValueOnce(validation.promise);
    const work = flow.addFiles("q1", row.form!.content.stem, [new File(["image"], "pending.png", { type: "image/png" })]);
    ctx.session.principalKey = `${id(91)}:teacher`; ctx.session.workspaceEpoch++; await flush(); validation.resolve({ mimeType: "image/png", width: 10, height: 10 }); await work;
    expect(flow.rows.value).toEqual([]); expect(URL.createObjectURL).not.toHaveBeenCalled(); expect(ctx.api.upload).not.toHaveBeenCalled();
  });
  it("非法图片上传成功响应按结果未知保留，不自动重传或保存空媒体", async () => {
    const { flow } = await use(); const row = flow.rows.value[0]!; flow.selectManual("q1", [id(71)]); const file = new File(["image"], "figure.png", { type: "image/png" });
    await flow.addFiles("q1", row.form!.content.stem, [file]); ctx.api.upload.mockResolvedValueOnce({ mediaId: "invalid" }); expect(await flow.confirm("q1")).toBe(false);
    const asset = Object.values(row.assets)[0]!; expect(asset.status).toBe("uncertain"); expect(row.uncertain).toBe(false); expect(ctx.api.update).not.toHaveBeenCalled(); expect(await flow.confirm("q1")).toBe(false); expect(ctx.api.upload).toHaveBeenCalledTimes(1);
    ctx.confirm.mockRejectedValueOnce(new Error("cancel")); await flow.retryAsset("q1", asset.key); expect(asset.status).toBe("uncertain");
    await flow.retryAsset("q1", asset.key); expect(asset.status).toBe("ready"); expect(await flow.confirm("q1")).toBe(true); expect(ctx.api.upload).toHaveBeenCalledTimes(2);
  });
  it("换批次后迟到图片上传不写旧题，也不让同File在新批次复用旧权限编号", async () => {
    const { flow, job } = await use(); const file = new File(["image"], "figure.png", { type: "image/png" }); const first = flow.rows.value[0]!; flow.selectManual("q1", [id(71)]); await flow.addFiles("q1", first.form!.content.stem, [file]);
    const pending = deferred<any>(); ctx.api.upload.mockReturnValueOnce(pending.promise); const oldWrite = flow.confirm("q1"); await flush(); expect(ctx.api.upload).toHaveBeenCalledTimes(1);
    const next = batch(); next.id = id(99); stored.get(id(1))!.importMatching!.jobId = id(99); job.value = next; await flush(); const second = flow.rows.value[0]!; expect(second).not.toBe(first);
    pending.resolve({ mediaId: id(61), originalName: file.name, mimeType: file.type, sizeBytes: file.size, contentUrl: `/api/v1/media/${id(61)}/content`, createdAt: time(2) }); expect(await oldWrite).toBe(false); expect(ctx.api.update).not.toHaveBeenCalled();
    flow.selectManual("q1", [id(71)]); await flow.addFiles("q1", second.form!.content.stem, [file]); expect(await flow.confirm("q1")).toBe(true); expect(ctx.api.upload).toHaveBeenCalledTimes(2); expect(ctx.api.update.mock.calls[0]![1].content.stem[1].mediaId).toBe(id(60));
  });
});

describe("审核摘要", () => {
  it("按题型显示答案并按不同图片编号计数", () => {
    const q = question(); expect(reviewAnswerText(q)).toBe("A"); q.content.questionType = "judge"; q.content.referenceAnswer = "false"; expect(reviewAnswerText(q)).toBe("错误");
    q.content.questionType = "blank"; q.content.referenceAnswer = ["温度", "质量"]; expect(reviewAnswerText(q)).toBe("1. 温度；2. 质量");
    q.content.stem.push({ type: "image", mediaId: id(60) }, { type: "image", mediaId: id(60) }); expect(reviewImageCount(q)).toBe(1);
    expect(freshReviewSuggestions(q, batch().items[0]!)).toBe(true);
  });
});
