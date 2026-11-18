import { beforeEach, afterEach, describe, expect, it, vi } from "vitest";
import { effectScope, nextTick, reactive, ref, type EffectScope } from "vue";
import { LiveApiError } from "../src/live/http";
import { newQuestion } from "../src/live/questions/model";
import { itemFromQuestion, serializePaper } from "../src/live/papers/model";
import type { PaperBody, PaperDetail, PaperSaveResult } from "../src/live/papers/types";
const ctx = vi.hoisted(() => ({ route: {} as any, session: {} as any, api: {} as any, questions: {} as any, replace: vi.fn(), push: vi.fn(), confirm: vi.fn(), allow: vi.fn() }));
vi.mock("vue-router", () => ({ useRoute: () => ctx.route, useRouter: () => ({ replace: ctx.replace, push: ctx.push }), onBeforeRouteUpdate: vi.fn() }));
vi.mock("element-plus", () => ({ ElMessageBox: { confirm: ctx.confirm } }));
vi.mock("../src/live/session", () => ({ useLiveSession: () => ctx.session }));
vi.mock("../src/live/papers/api", () => ({ usePaperApi: () => ctx.api }));
vi.mock("../src/live/questions/api", () => ({ useQuestionApi: () => ctx.questions }));
vi.mock("../src/live/roster/draft-guard", () => ({ useDraftGuard: () => ({ allow: ctx.allow, pending: ref(false), visible: ref(false), settle: vi.fn() }) }));
import { usePaperEditor } from "../src/live/papers/editor-flow";
const uuid = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const time = "2026-11-10T10:00:00.123456Z", newer = "2026-11-10T10:01:00.654321Z";
function record(body: PaperBody, id = uuid(50)): PaperSaveResult {
  const items = body.items.map((item, i) => ({ ...item, paperItemId: item.paperItemId ?? uuid(100 + i) }));
  return { paper: { ...body, items, id, createdBy: uuid(2), status: "draft", questionCount: items.length, fullScore: items.reduce((s, i) => s + Math.round(i.score * 100), 0) / 100, createdAt: time, updatedAt: time, allowedActions: ["read", "edit", "copy", "archive", "delete"] }, itemIdMap: body.items.flatMap((item, i) => item.paperItemId === null ? [{ clientItemKey: item.clientItemKey, paperItemId: items[i]!.paperItemId }] : []) };
}
function question(n = 1) { const q = newQuestion("科学"); q.content.knowledgePointIds = [uuid(900)]; q.content.questionType = "essay"; q.content.options = []; q.content.stem = [{ type: "text", text: "来源题" }]; return { ...q, id: uuid(n), status: "active" as const, createdBy: uuid(2), createdAt: time, updatedAt: time, allowedActions: ["read" as const] }; }
const emptyBody = (): PaperBody => ({ title: "试卷", subject: "科学", description: "", items: [] });
let scope: EffectScope;
beforeEach(() => {
  vi.useFakeTimers(); vi.spyOn(console, "warn").mockImplementation(() => {}); ctx.confirm.mockReset().mockResolvedValue(true); ctx.allow.mockReset().mockResolvedValue(true); ctx.replace.mockReset().mockResolvedValue(undefined); ctx.push.mockReset().mockResolvedValue(undefined);
  ctx.route = reactive({ params: {} as Record<string, string>, query: {} as Record<string, string>, path: "/live/teacher/papers/new", fullPath: "/live/teacher/papers/new" });
  ctx.session = reactive({ principalKey: "teacher:teacher", user: { id: "teacher" }, scopeEpoch: 1, checking: false, busy: false, error: "", state: { authenticated: true } });
  ctx.api = { get: vi.fn(), create: vi.fn(), update: vi.fn(), copy: vi.fn(), archive: vi.fn(), remove: vi.fn() }; ctx.questions = { get: vi.fn(), list: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 10 }), upload: vi.fn() };
  scope = effectScope();
});
afterEach(() => { scope.stop(); vi.clearAllTimers(); vi.useRealTimers(); vi.restoreAllMocks(); });
async function flush() { await Promise.resolve(); await Promise.resolve(); await nextTick(); }
function use() { return scope.run(usePaperEditor)!; }
async function existing() {
  const saved = record(emptyBody()).paper; ctx.route.params.paperId = saved.id; ctx.route.path = `/live/teacher/papers/${saved.id}/edit`; ctx.api.get.mockResolvedValue(saved); const flow = use(); await flush(); return { flow, saved };
}
describe("整卷编辑保存与恢复", () => {
  it("guard保存后退出失败仍用已确认ID执行PUT，不再次POST", async () => {
    const flow = use(); flow.draft.title = "新试卷"; flow.subjectInput.value = "科学"; await flow.changeSubject();
    const result = record(serializePaper(flow.draft)); ctx.api.create.mockResolvedValue(result); expect(await flow.save(false)).toBe(true); expect(flow.effectiveId.value).toBe(result.paper.id);
    flow.draft.title = "退出失败后修改"; ctx.api.update.mockImplementation((_id: string, body: PaperBody) => record(body)); expect(await flow.save(false)).toBe(true);
    expect(ctx.api.create).toHaveBeenCalledTimes(1); expect(ctx.api.update).toHaveBeenCalledWith(result.paper.id, expect.objectContaining({ title: "退出失败后修改" }), time);
  });
  it("映射缺失保已知parentID与草稿，禁再次保存；完整读取恢复正式编号", async () => {
    const flow = use(); flow.draft.title = "新试卷"; flow.subjectInput.value = "科学"; await flow.changeSubject(); flow.draft.items.push(itemFromQuestion(question(), "temp-1"));
    const saved = record(serializePaper(flow.draft)); ctx.api.create.mockResolvedValue({ ...saved, itemIdMap: [] }); expect(await flow.save(false)).toBe(false);
    expect(flow.effectiveId.value).toBe(saved.paper.id); expect(flow.uncertain.value).toBe(true); expect(flow.showDraft.value).toBe(true); expect(flow.readonly.value).toBe(false); expect(flow.disabled.value).toBe(true); expect(flow.draft.items[0]!.paperItemId).toBeNull(); expect(await flow.save(false)).toBe(false); expect(ctx.api.create).toHaveBeenCalledTimes(1);
    ctx.api.get.mockResolvedValue(saved.paper); await flow.reload(); expect(flow.uncertain.value).toBe(false); expect(flow.draft.items[0]!.paperItemId).toBe(saved.paper.items[0]!.paperItemId);
  });
  it("未知创建已知ID后若重读403/404，不暴露不可读对象工作区", async () => {
    const flow = use(); flow.draft.title = "保留输入"; flow.subjectInput.value = "科学"; await flow.changeSubject(); flow.draft.items.push(itemFromQuestion(question(), "temp")); const saved = record(serializePaper(flow.draft));
    ctx.api.create.mockResolvedValue({ ...saved, itemIdMap: [] }); await flow.save(false); expect(flow.showDraft.value).toBe(true);
    ctx.api.get.mockRejectedValue(new LiveApiError(404, "RESOURCE_NOT_FOUND", "missing")); await flow.reload(); expect(flow.showDraft.value).toBe(false); expect(flow.disabled.value).toBe(true);
  });
  it("完整但编号不匹配的读取响应不得覆盖当前卷或改变写入目标", async () => {
    const { flow, saved } = await existing(); ctx.api.get.mockResolvedValue(record({ ...emptyBody(), title: "错误的其他试卷" }, uuid(80)).paper);
    await flow.load(); expect(flow.detail.value?.id).toBe(saved.id); expect(flow.effectiveId.value).toBe(saved.id); expect(flow.draft.title).toBe(saved.title); expect(flow.readFailed.value).toBe(true); expect(flow.errorCode.value).toBe("INVALID_RESPONSE"); expect(flow.disabled.value).toBe(true);
  });
  it("焦点后台读取不改变dirty基线：保存和删除均旧token409且保留输入", async () => {
    const { flow, saved } = await existing(); flow.draft.title = "当前输入"; ctx.api.get.mockResolvedValue({ ...saved, title: "他窗已更新", updatedAt: newer }); ctx.session.scopeEpoch++; await flush();
    expect(flow.detail.value?.updatedAt).toBe(time); expect(flow.draft.title).toBe("当前输入"); ctx.api.update.mockRejectedValue(new LiveApiError(409, "UPDATE_CONFLICT", "conflict")); await flow.save(false); expect(ctx.api.update.mock.calls[0][2]).toBe(time);
    ctx.api.remove.mockRejectedValue(new LiveApiError(409, "UPDATE_CONFLICT", "conflict")); await flow.action("delete"); expect(ctx.api.remove).toHaveBeenCalledWith(saved.id, time); expect(ctx.allow).not.toHaveBeenCalled(); expect(flow.draft.title).toBe("当前输入");
  });
  it("写成功读失败只重读，不多一次POST且保存过的编号仍在", async () => {
    const flow = use(); flow.draft.title = "新试卷"; flow.subjectInput.value = "科学"; await flow.changeSubject(); const saved = record(serializePaper(flow.draft)); ctx.api.create.mockResolvedValue(saved); ctx.api.get.mockRejectedValue(new LiveApiError(503, "DEPENDENCY_UNAVAILABLE", "read failed"));
    expect(await flow.save()).toBe(true); expect(flow.readFailed.value).toBe(true); expect(flow.error.value).toContain("整卷已保存"); expect(flow.effectiveId.value).toBe(saved.paper.id);
    ctx.api.get.mockResolvedValue(saved.paper); await flow.reload(); expect(flow.readFailed.value).toBe(false); expect(ctx.api.create).toHaveBeenCalledTimes(1);
  });
  it("未知删除读取404确认已删返回列表，重新读取失败不提前清uncertain", async () => {
    const { flow } = await existing(); ctx.api.remove.mockRejectedValue(new LiveApiError(503, "DEPENDENCY_UNAVAILABLE", "unknown")); await flow.action("delete"); expect(flow.uncertainAction.value).toBe("delete");
    ctx.api.get.mockRejectedValueOnce(new LiveApiError(503, "DEPENDENCY_UNAVAILABLE", "read failed")); await flow.reload(); expect(flow.uncertainAction.value).toBe("delete");
    ctx.api.get.mockRejectedValueOnce(new LiveApiError(404, "RESOURCE_NOT_FOUND", "missing")); await flow.reload(); expect(ctx.push).toHaveBeenCalledWith(expect.objectContaining({ path: "/live/teacher/papers" })); expect(ctx.api.remove).toHaveBeenCalledTimes(1);
  });
  it("坏复制保已知副本ID且不自动导航，重新读取副本才解除未知状态", async () => {
    const { flow } = await existing(); ctx.api.copy.mockResolvedValue({ id: uuid(80), items: "broken" }); await flow.action("copy"); expect(flow.uncertainAction.value).toBe("copy"); expect(flow.effectiveId.value).toBe(uuid(80)); await vi.runOnlyPendingTimersAsync(); expect(ctx.replace).not.toHaveBeenCalled();
    ctx.api.get.mockResolvedValue(record(emptyBody(), uuid(80)).paper); await flow.reload(); expect(flow.uncertain.value).toBe(false); expect(ctx.api.get).toHaveBeenLastCalledWith(uuid(80), expect.any(AbortSignal));
  });
  it("批量读取失败一项都不加入且保留选择；重复加入先确认", async () => {
    const flow = use(); flow.subjectInput.value = "科学"; await flow.changeSubject(); await flow.openPicker(); flow.pickerSelectedIds.value = [uuid(1), uuid(2)];
    ctx.questions.get.mockImplementation((id: string) => id === uuid(1) ? Promise.resolve(question(1)) : Promise.reject(new Error("failed"))); await flow.addChosen(flow.pickerSelectedIds.value); expect(flow.draft.items).toHaveLength(0); expect(flow.pickerSelectedIds.value).toHaveLength(2);
    ctx.questions.get.mockImplementation((id: string) => Promise.resolve(question(id === uuid(1) ? 1 : 2))); await flow.addChosen(flow.pickerSelectedIds.value); expect(flow.draft.items).toHaveLength(2);
    ctx.confirm.mockRejectedValueOnce(new Error("cancel")); await flow.addChosen([uuid(1)]); expect(flow.draft.items).toHaveLength(2); expect(ctx.confirm).toHaveBeenLastCalledWith(expect.any(String), "重复来源题", expect.any(Object));
  });
  it("换科取消保持整卷，确认只清本地；编辑到new真实切换不携旧卷", async () => {
    const { flow } = await existing(); flow.draft.items.push(itemFromQuestion(question(), "temp")); flow.subjectInput.value = "数学"; ctx.confirm.mockRejectedValueOnce(new Error("cancel")); await flow.changeSubject(); expect(flow.draft.subject).toBe("科学"); expect(flow.draft.items).toHaveLength(1);
    flow.subjectInput.value = "数学"; await flow.changeSubject(); expect(flow.draft.subject).toBe("数学"); expect(flow.draft.items).toHaveLength(0); expect(ctx.api.update).not.toHaveBeenCalled();
    ctx.route.params = {}; ctx.route.path = "/live/teacher/papers/new"; await flush(); expect(flow.draft.title).toBe(""); expect(flow.draft.subject).toBe(""); expect(flow.effectiveId.value).toBe("");
  });
});
