import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { effectScope, nextTick, reactive, ref, type EffectScope } from "vue";
const ctx = vi.hoisted(() => ({ api: {} as any, knowledge: {} as any, session: {} as any, route: {} as any, confirm: vi.fn() }));
vi.mock("../src/live/session", () => ({ useLiveSession: () => ctx.session }));
vi.mock("../src/live/questions/api", () => ({ useQuestionApi: () => ctx.api }));
vi.mock("../src/live/knowledge/api", () => ({ useKnowledgeApi: () => ctx.knowledge }));
vi.mock("element-plus", () => ({ ElMessageBox: { confirm: ctx.confirm } }));
vi.mock("vue-router", () => ({ useRoute: () => ctx.route, useRouter: () => ({ replace: vi.fn(), push: vi.fn() }), onBeforeRouteUpdate: vi.fn() }));
vi.mock("../src/live/roster/draft-guard", () => ({ useDraftGuard: () => ({ visible: ref(false), pending: ref(false), allow: async () => true, settle: vi.fn() }) }));
import { useQuestionEditor } from "../src/live/questions/editor-flow";
const id = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const time = "2026-11-17T00:00:00.123456Z", nextTime = "2026-11-17T00:00:01.123456Z";
const context = () => ({ jobId: id(2), importKey: "q1", sourceNumber: "01", bookId: id(3), runId: id(4), basedOnUpdatedAt: time, status: "matched", suggestions: [{ knowledgePointId: id(10), path: ["五上", "光", "传播", "直线传播"], reason: "考查传播", evidence: "传播路径" }], warnings: [], error: null, stale: false, matchingAvailable: true });
const record = () => ({ id: id(1), status: "draft", createdBy: id(99), createdAt: time, updatedAt: time, allowedActions: ["edit", "activate", "delete"], defaultScore: 5, content: { questionType: "judge", subject: "科学", stem: [{ type: "text", text: "光沿直线传播。" }], options: [], blankCount: 0, referenceAnswer: "true", rubric: "", knowledgePointIds: [] }, importMatching: context() });
function nodes() { return [{ id: id(3), parentId: null, nodeType: "book", subject: "科学" }, { id: id(7), parentId: id(3), nodeType: "unit" }, { id: id(8), parentId: id(7), nodeType: "lesson" }, { id: id(10), parentId: id(8), nodeType: "point" }].map((n) => ({ ...n, name: n.nodeType, status: "active", effectiveActive: true, selectable: n.nodeType === "point", sortOrder: 0 })); }
let scope: EffectScope;
beforeEach(() => {
  vi.spyOn(console, "warn").mockImplementation(() => {}); ctx.confirm.mockResolvedValue(true);
  ctx.session = reactive({ principalKey: "teacher", user: { id: id(99), role: "teacher" }, workspaceEpoch: 1, scopeEpoch: 1, state: {}, checking: false, error: "", ensureSession: vi.fn() });
  ctx.route = reactive({ params: { questionId: id(1) }, query: { status: "draft", importJobId: id(2) }, path: `/live/teacher/questions/${id(1)}/edit` });
  ctx.api = { get: vi.fn().mockResolvedValue(record()), update: vi.fn().mockImplementation(async (_id, body) => ({ ...record(), content: body.content, updatedAt: nextTime, importMatching: { ...context(), stale: true } })), status: vi.fn().mockImplementation(async (_id, status) => ({ ...record(), status, updatedAt: nextTime })) };
  ctx.knowledge = { list: vi.fn().mockResolvedValue({ items: nodes() }) }; scope = effectScope();
});
afterEach(() => { scope.stop(); vi.restoreAllMocks(); });
async function use() { const flow = scope.run(() => useQuestionEditor())!; await nextTick(); await Promise.resolve(); await nextTick(); return flow; }
describe("导入草稿的建议校对与确认", () => {
  it("采用只改变本地知识点；保存才提交run与原版本，成功清除采用标记", async () => {
    const flow = await use(); await flow.applyMatchingSuggestions([id(10)]);
    expect(flow.draft.content.knowledgePointIds).toEqual([id(10)]); expect(flow.dirty.value).toBe(true); expect(ctx.api.update).not.toHaveBeenCalled();
    expect(flow.matchingBookId.value).toBe(id(3)); expect(flow.listLocation.value.path).toBe(`/live/teacher/questions/imports/${id(2)}`);
    expect(await flow.save(false, true)).toBe(true); expect(ctx.api.update.mock.calls[0][1].knowledgeMatchingReview).toEqual({ runId: id(4), basedOnUpdatedAt: time });
    expect(ctx.api.update.mock.calls[0][2]).toBe(time); expect(flow.matchingReview.value).toBeNull();
  });
  it("改题面使建议过期，不允许静默采用；采用后再改题面也阻止按旧建议保存", async () => {
    const flow = await use(); await flow.applyMatchingSuggestions([id(10)]); flow.draft.content.stem = [{ type: "text", text: "题面已经改变" }];
    expect(flow.matchingStale.value).toBe(true); expect(await flow.save(false, true)).toBe(false); expect(ctx.api.update).not.toHaveBeenCalled(); expect(flow.error.value).toContain("过期");
    await flow.manualMatching(); expect(await flow.save(false, true)).toBe(true); expect(ctx.api.update.mock.calls[0][1]).not.toHaveProperty("knowledgeMatchingReview");
  });
  it("目录停用或跨册建议不采用，也不覆盖已输入题面", async () => {
    const flow = await use(); ctx.knowledge.list.mockResolvedValue({ items: nodes().map((n) => n.nodeType === "point" ? { ...n, effectiveActive: false } : n) });
    await flow.applyMatchingSuggestions([id(10)]); expect(flow.draft.content.knowledgePointIds).toEqual([]); expect(flow.error.value).toContain("停用");
    expect(flow.draft.content.stem).toEqual([{ type: "text", text: "光沿直线传播。" }]);
  });
  it("手选知识点不依赖AI，确认先保存再A10，保留原题号", async () => {
    const flow = await use(); flow.draft.content.knowledgePointIds = [id(10)]; await flow.activate();
    expect(ctx.api.update).toHaveBeenCalledTimes(1); expect(ctx.api.update.mock.calls[0][1]).not.toHaveProperty("knowledgeMatchingReview");
    expect(ctx.api.status).toHaveBeenCalledWith(id(1), "active", nextTime); expect(flow.detail.value?.id).toBe(id(1)); expect(flow.detail.value?.status).toBe("active");
  });
  it("采用过程读取目录期间的新输入不会被迟到结果覆盖", async () => {
    const flow = await use(); let resolve!: (v: unknown) => void; ctx.knowledge.list.mockReturnValue(new Promise((yes) => { resolve = yes; }));
    const adoption = flow.applyMatchingSuggestions([id(10)]); flow.draft.content.referenceAnswer = "false"; resolve({ items: nodes() }); await adoption;
    expect(flow.draft.content.referenceAnswer).toBe("false"); expect(flow.draft.content.knowledgePointIds).toEqual([]); expect(flow.matchingReview.value).toBeNull();
  });
  it("从编辑页返回同批次时恢复汇总筛选、搜索和展开题，忽略任意跳转字段", async () => {
    Object.assign(ctx.route.query, { reviewView: "attention", reviewSearch: "光传播", reviewItem: "q1", redirect: "https://example.invalid", returnUrl: "/live/account" });
    const flow = await use();
    expect(flow.listLocation.value).toEqual({ path: `/live/teacher/questions/imports/${id(2)}`, query: { reviewView: "attention", reviewSearch: "光传播", reviewItem: "q1" } });
    ctx.route.query.importJobId = id(999);
    expect(flow.listLocation.value.path).toBe("/live/teacher/questions");
  });
  it("不接受重复或过长的审核位置参数", async () => {
    Object.assign(ctx.route.query, { reviewView: ["all", "failed"], reviewSearch: "x".repeat(201), reviewItem: "q1\nother" });
    const flow = await use();
    expect(flow.listLocation.value).toEqual({ path: `/live/teacher/questions/imports/${id(2)}`, query: {} });
  });
});
