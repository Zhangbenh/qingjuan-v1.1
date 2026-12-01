import { beforeEach, afterEach, describe, expect, it, vi } from "vitest";
import { effectScope, nextTick, reactive, ref, type EffectScope } from "vue";
import { LiveApiError } from "../src/live/http";
import { newQuestion } from "../src/live/questions/model";
import type { QuestionSummary } from "../src/live/questions/types";
import { itemFromQuestion, serializePaper } from "../src/live/papers/model";
import type { PaperBody, PaperDetail, PaperSaveResult } from "../src/live/papers/types";
const ctx = vi.hoisted(() => ({ route: {} as any, historyState: {} as Record<string, unknown>, validateImage: vi.fn(), session: {} as any, api: {} as any, questions: {} as any, replace: vi.fn(), push: vi.fn(), confirm: vi.fn(), allow: vi.fn() }));
vi.mock("vue-router", () => ({ useRoute: () => ctx.route, useRouter: () => ({ replace: ctx.replace, push: ctx.push, options: { history: { state: ctx.historyState } } }), onBeforeRouteUpdate: vi.fn() }));
vi.mock("element-plus", () => ({ ElMessageBox: { confirm: ctx.confirm } }));
vi.mock("../src/live/session", () => ({ useLiveSession: () => ctx.session }));
vi.mock("../src/live/papers/api", () => ({ usePaperApi: () => ctx.api }));
vi.mock("../src/live/questions/api", () => ({ useQuestionApi: () => ctx.questions }));
vi.mock("../src/live/questions/image-validation", () => ({ validateImageFile: ctx.validateImage }));
vi.mock("../src/live/roster/draft-guard", () => ({ useDraftGuard: () => ({ allow: ctx.allow, pending: ref(false), visible: ref(false), settle: vi.fn() }) }));
import { usePaperEditor } from "../src/live/papers/editor-flow";
const uuid = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const time = "2026-11-10T10:00:00.123456Z", newer = "2026-11-10T10:01:00.654321Z";
function record(body: PaperBody, id = uuid(50)): PaperSaveResult {
  const items = body.items.map((item, i) => ({ ...item, paperItemId: item.paperItemId ?? uuid(100 + i) }));
  return { paper: { ...body, items, id, createdBy: uuid(2), status: "draft", questionCount: items.length, fullScore: items.reduce((s, i) => s + Math.round(i.score * 100), 0) / 100, createdAt: time, updatedAt: time, allowedActions: ["read", "edit", "copy", "archive", "delete"] }, itemIdMap: body.items.flatMap((item, i) => item.paperItemId === null ? [{ clientItemKey: item.clientItemKey, paperItemId: items[i]!.paperItemId }] : []) };
}
function question(n = 1) { const q = newQuestion("科学"); q.content.knowledgePointIds = [uuid(900)]; q.content.questionType = "essay"; q.content.options = []; q.content.stem = [{ type: "text", text: "来源题" }]; return { ...q, id: uuid(n), status: "active" as const, createdBy: uuid(2), createdAt: time, updatedAt: time, allowedActions: ["read" as const] }; }
function summary(n: number): QuestionSummary {
  const record = question(n);
  return { id: record.id, subject: record.content.subject, questionType: record.content.questionType, stemPreview: `来源题 ${n}`, knowledgeTags: [], defaultScore: record.defaultScore, status: record.status, updatedAt: record.updatedAt, allowedActions: record.allowedActions };
}
const emptyBody = (): PaperBody => ({ title: "试卷", subject: "科学", description: "", items: [] });
let scope: EffectScope;
beforeEach(() => {
  vi.useFakeTimers(); vi.spyOn(console, "warn").mockImplementation(() => {}); ctx.confirm.mockReset().mockResolvedValue(true); ctx.allow.mockReset().mockResolvedValue(true); ctx.replace.mockReset().mockResolvedValue(undefined); ctx.push.mockReset().mockResolvedValue(undefined);
  ctx.route = reactive({ params: {} as Record<string, string>, query: {} as Record<string, string>, path: "/live/teacher/papers/new", fullPath: "/live/teacher/papers/new" });
  ctx.session = reactive({ principalKey: "teacher:teacher", user: { id: "teacher" }, scopeEpoch: 1, checking: false, busy: false, error: "", state: { authenticated: true } });
  ctx.api = { get: vi.fn(), create: vi.fn(), update: vi.fn(), copy: vi.fn(), archive: vi.fn(), remove: vi.fn() }; ctx.questions = { get: vi.fn(), upload: vi.fn() };
  ctx.historyState = {};
  ctx.validateImage.mockReset().mockResolvedValue(undefined);
  scope = effectScope();
});
afterEach(() => { scope.stop(); vi.clearAllTimers(); vi.useRealTimers(); vi.restoreAllMocks(); });
async function flush() { await Promise.resolve(); await Promise.resolve(); await nextTick(); }
function use() { return scope.run(usePaperEditor)!; }
async function existing() {
  const saved = record(emptyBody()).paper; ctx.route.params.paperId = saved.id; ctx.route.path = `/live/teacher/papers/${saved.id}/edit`; ctx.api.get.mockResolvedValue(saved); const flow = use(); await flush(); return { flow, saved };
}
async function newDraft(title = "新试卷", flow = use()) {
  expect(await flow.applyPaperInfo({ title, subject: "科学", description: "" })).toBe(true);
  return flow;
}
describe("整卷编辑保存与恢复", () => {
  it("新建读取一次有效历史状态，查询参数和以后变化的历史状态不覆盖当前输入", async () => {
    ctx.route.query = { title: "查询标题", subject: "查询学科" };
    ctx.historyState.qingjuanNewPaper = { title: " 初始卷头 ", subject: " 科学 ", description: "开始说明" };
    ctx.historyState.qingjuanNewPaperOwner = ctx.session.principalKey;
    const flow = use();
    expect(flow.draft).toMatchObject({ title: "初始卷头", subject: "科学", description: "开始说明", items: [] });
    expect(flow.dirty.value).toBe(true);
    ctx.historyState.qingjuanNewPaper = { title: "别的卷头", subject: "别的学科", description: "" };
    ctx.session.scopeEpoch++;
    await flush();
    expect(flow.draft.title).toBe("初始卷头");
  });
  it("无效的历史状态和卷头提交均不修改当前草稿", async () => {
    ctx.historyState.qingjuanNewPaper = { title: "缺学科", subject: false, description: "" };
    ctx.historyState.qingjuanNewPaperOwner = ctx.session.principalKey;
    const flow = use();
    expect(flow.draft).toMatchObject({ title: "", subject: "", description: "" });
    expect(await flow.applyPaperInfo({ title: "  ", subject: "科学", description: "" })).toBe(false);
    expect(flow.paperInfoError.value).toContain("试卷名称");
    expect(flow.draft).toMatchObject({ title: "", subject: "", description: "" });
  });
  it("新建历史状态中的卷头只供原账号恢复", () => {
    ctx.historyState.qingjuanNewPaper = { title: "上一账号的卷头", subject: "科学", description: "" };
    ctx.historyState.qingjuanNewPaperOwner = "other:teacher";
    const flow = use();
    expect(flow.draft).toMatchObject({ title: "", subject: "", description: "" });
    expect(flow.dirty.value).toBe(false);
  });
  it("单题取消丢弃分值、题干和解析修改，确认应用前先校验，顺序不变", async () => {
    const flow = await newDraft();
    flow.draft.items.push(itemFromQuestion(question(1), "first"), itemFromQuestion(question(2), "second"));
    const item = flow.draft.items[1]!;
    flow.openItemEditor(item);
    expect(ctx.replace).toHaveBeenLastCalledWith({ query: { itemId: "second", blankPage: undefined } });
    flow.editingItem.value!.scoreInput = "8";
    flow.editingItem.value!.question.content.stem = [{ type: "text", text: "暂存题干" }];
    flow.editingItem.value!.explanation = "暂存解析";
    expect(item.scoreInput).toBe("5");
    flow.cancelItemEdit();
    expect(item.question.content.stem).toEqual([{ type: "text", text: "来源题" }]);
    expect(item.explanation).toBeUndefined();

    flow.openItemEditor(item);
    flow.editingItem.value!.scoreInput = "1e2";
    expect(flow.finishItemEdit()).toBe(false);
    expect(flow.itemEditError.value).toContain("本卷分值");
    flow.editingItem.value!.scoreInput = "7.5";
    flow.editingItem.value!.explanation = "字".repeat(10001);
    expect(flow.finishItemEdit()).toBe(false);
    expect(flow.itemEditError.value).toContain("解题解析");
    flow.editingItem.value!.explanation = "已应用解析\n第二行";
    flow.editingItem.value!.question.content.stem = [{ type: "text", text: "已应用题干" }];
    expect(flow.finishItemEdit()).toBe(true);
    expect(flow.editingItem.value).toBeNull();
    expect(flow.draft.items.map((row) => row.key)).toEqual(["first", "second"]);
    expect(flow.draft.items[1]).toMatchObject({ scoreInput: "7.5", explanation: "已应用解析\n第二行", question: { content: { stem: [{ type: "text", text: "已应用题干" }] } } });
    flow.openItemEditor(item);
    expect(flow.editingItem.value!.explanation).toBe("已应用解析\n第二行");
    flow.editingItem.value!.explanation = "";
    expect(flow.finishItemEdit()).toBe(true);
    expect(serializePaper(flow.draft).items[1]!.explanation).toBe("");
  });
  it("取消释放本题暂存图片，应用后图片保留并随整卷保存", async () => {
    const flow = await newDraft();
    flow.draft.items.push(itemFromQuestion(question(), "first"));
    const createUrl = vi.spyOn(URL, "createObjectURL").mockReturnValueOnce("blob:discard").mockReturnValueOnce("blob:keep");
    const revokeUrl = vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    const file = new File(["image"], "picture.png", { type: "image/png" });
    const row = flow.draft.items[0]!;
    flow.openItemEditor(row);
    await flow.addFiles(flow.editingItem.value!.question.content.stem, [file]);
    flow.cancelItemEdit();
    expect(revokeUrl).toHaveBeenCalledWith("blob:discard");
    expect(row.question.content.stem).toHaveLength(1);

    flow.openItemEditor(row);
    await flow.addFiles(flow.editingItem.value!.question.content.stem, [file]);
    expect(flow.finishItemEdit()).toBe(true);
    expect(createUrl).toHaveBeenCalledTimes(2);
    expect(revokeUrl).not.toHaveBeenCalledWith("blob:keep");
    expect(Object.values(flow.assets.value)).toHaveLength(1);
    ctx.questions.upload.mockResolvedValue({ mediaId: uuid(901) });
    ctx.api.create.mockImplementation((body: PaperBody) => record(body));
    expect(await flow.save(false)).toBe(true);
    expect(ctx.questions.upload).toHaveBeenCalledWith(file);
    expect(flow.draft.items[0]!.question.content.stem[1]).toMatchObject({ type: "image", mediaId: uuid(901) });
    expect(revokeUrl).toHaveBeenCalledWith("blob:keep");
  });
  it("旧题暂存图片的校验完成时不会影响随后打开的另一题", async () => {
    const flow = await newDraft();
    flow.draft.items.push(itemFromQuestion(question(1), "first"), itemFromQuestion(question(2), "second"));
    const createUrl = vi.spyOn(URL, "createObjectURL");
    let resolved!: () => void;
    ctx.validateImage.mockReturnValueOnce(new Promise<void>((resolve) => { resolved = resolve; }));
    flow.openItemEditor(flow.draft.items[0]!);
    const pending = flow.addFiles(flow.editingItem.value!.question.content.stem, [new File(["test"], "paper.png")]);
    flow.cancelItemEdit();
    flow.openItemEditor(flow.draft.items[1]!);
    resolved();
    await pending;
    expect(createUrl).not.toHaveBeenCalled();
    expect(Object.values(flow.assets.value)).toHaveLength(0);
    expect(flow.editingItem.value?.key).toBe("second");
  });
  it("服务器确认试卷锁定后关闭单题暂存，保留已经应用的卷内草稿", async () => {
    const { flow, saved } = await existing();
    flow.draft.items.push(itemFromQuestion(question(), "first"));
    flow.openItemEditor(flow.draft.items[0]!);
    flow.editingItem.value!.scoreInput = "8";
    ctx.api.get.mockResolvedValue({ ...saved, status: "locked", allowedActions: ["read", "copy"] });
    await flow.load();
    expect(flow.editingItem.value).toBeNull();
    expect(flow.readonly.value).toBe(true);
    expect(flow.draft.items[0]?.scoreInput).toBe("5");
    expect(flow.detail.value?.updatedAt).toBe(saved.updatedAt);
    expect(await flow.save(false)).toBe(false);
  });
  it("guard保存后退出失败仍用已确认ID执行PUT，不再次POST", async () => {
    const flow = await newDraft("新试卷");
    const result = record(serializePaper(flow.draft)); ctx.api.create.mockResolvedValue(result); expect(await flow.save(false)).toBe(true); expect(flow.effectiveId.value).toBe(result.paper.id);
    flow.draft.title = "退出失败后修改"; ctx.api.update.mockImplementation((_id: string, body: PaperBody) => record(body)); expect(await flow.save(false)).toBe(true);
    expect(ctx.api.create).toHaveBeenCalledTimes(1); expect(ctx.api.update).toHaveBeenCalledWith(result.paper.id, expect.objectContaining({ title: "退出失败后修改" }), time);
  });
  it("映射缺失保已知parentID与草稿，禁再次保存；完整读取恢复正式编号", async () => {
    const flow = await newDraft("新试卷"); flow.draft.items.push(itemFromQuestion(question(), "temp-1"));
    const saved = record(serializePaper(flow.draft)); ctx.api.create.mockResolvedValue({ ...saved, itemIdMap: [] }); expect(await flow.save(false)).toBe(false);
    expect(flow.effectiveId.value).toBe(saved.paper.id); expect(flow.uncertain.value).toBe(true); expect(flow.showDraft.value).toBe(true); expect(flow.readonly.value).toBe(false); expect(flow.disabled.value).toBe(true); expect(flow.draft.items[0]!.paperItemId).toBeNull(); expect(await flow.save(false)).toBe(false); expect(ctx.api.create).toHaveBeenCalledTimes(1);
    ctx.api.get.mockResolvedValue(saved.paper); await flow.reload(); expect(flow.uncertain.value).toBe(false); expect(flow.draft.items[0]!.paperItemId).toBe(saved.paper.items[0]!.paperItemId);
  });
  it("未知创建已知ID后若重读403/404，不暴露不可读对象工作区", async () => {
    const flow = await newDraft("保留输入"); flow.draft.items.push(itemFromQuestion(question(), "temp")); const saved = record(serializePaper(flow.draft));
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
    const flow = await newDraft("新试卷"); const saved = record(serializePaper(flow.draft)); ctx.api.create.mockResolvedValue(saved); ctx.api.get.mockRejectedValue(new LiveApiError(503, "DEPENDENCY_UNAVAILABLE", "read failed"));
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
  it("勾选去重并保留选取顺序，单题只移除自己的勾选", async () => {
    const flow = await newDraft();
    const rows = [summary(2), summary(3), summary(1)];
    rows.forEach((row) => flow.togglePicker(row, true));
    flow.togglePicker(rows[0]!, true);
    expect(flow.pickerSelected.value.map(({ id }) => id)).toEqual([uuid(2), uuid(3), uuid(1)]);

    ctx.questions.get.mockImplementation((id: string) => Promise.resolve(question(Number(id.slice(-12)))));
    await flow.addChosen([rows[1]!]);
    expect(flow.draft.items.map(({ sourceQuestionId }) => sourceQuestionId)).toEqual([uuid(3)]);
    expect(flow.pickerNotice.value).toContain("第1题");
    expect(flow.pickerSelected.value.map(({ id }) => id)).toEqual([uuid(2), uuid(1)]);
    await flow.addChosen(flow.pickerSelected.value);
    expect(flow.draft.items.map(({ sourceQuestionId }) => sourceQuestionId)).toEqual([uuid(3), uuid(2), uuid(1)]);
    expect(flow.pickerNotice.value).toContain("第2–3题");
    expect(flow.pickerSelected.value).toEqual([]);

    ctx.confirm.mockRejectedValueOnce(new Error("cancel"));
    await flow.addChosen([rows[0]!]);
    expect(ctx.confirm).toHaveBeenLastCalledWith(expect.any(String), "重复来源题", expect.any(Object));
    expect(flow.draft.items).toHaveLength(3);
    await flow.addChosen([rows[0]!]);
    expect(flow.inPaperQuestionNumbers.value.get(uuid(2))).toEqual([2, 4]);
    flow.moveItem(3, -1);
    expect(flow.inPaperQuestionNumbers.value.get(uuid(2))).toEqual([2, 3]);
  });
  it("批量读取或题目状态变化时指明失败来源，一项都不加入并保留整批勾选", async () => {
    const flow = await newDraft();
    const rows = [summary(1), summary(2)];
    rows.forEach((row) => flow.togglePicker(row, true));
    ctx.questions.get.mockResolvedValueOnce(question(1)).mockRejectedValueOnce(new Error("读取失败"));
    await flow.addChosen(flow.pickerSelected.value);
    expect(flow.pickerError.value).toContain("来源题 2");
    expect(flow.pickerError.value).toContain("本次没有加入任何题目");
    expect(flow.draft.items).toHaveLength(0);
    expect(flow.pickerSelected.value).toEqual(rows);

    ctx.questions.get.mockResolvedValueOnce(question(1)).mockResolvedValueOnce({ ...question(2), status: "archived" });
    await flow.addChosen(flow.pickerSelected.value);
    expect(flow.pickerError.value).toContain("题目当前不可用于组卷");
    expect(flow.draft.items).toHaveLength(0);
    expect(flow.pickerSelected.value).toEqual(rows);
  });
  it("同一草稿保存后保留待选题，明确重读取回服务器版本后清除", async () => {
    const { flow, saved } = await existing();
    flow.togglePicker(summary(1), true);
    flow.draft.title = "另存的标题";
    ctx.api.update.mockImplementation((_id: string, body: PaperBody) => record(body, saved.id));
    expect(await flow.save(false)).toBe(true);
    expect(flow.pickerSelected.value).toEqual([summary(1)]);
    await flow.reload();
    expect(flow.pickerSelected.value).toEqual([]);
  });
  it("同一账号重新核验中断加题但保留勾选，换账号清除勾选及预览", async () => {
    const flow = await newDraft();
    const row = summary(1);
    flow.togglePicker(row, true);
    let release!: (record: ReturnType<typeof question>) => void;
    ctx.questions.get.mockReturnValueOnce(new Promise((resolve) => { release = resolve; }));
    const adding = flow.addChosen([row]);
    const signal: AbortSignal = ctx.questions.get.mock.calls[0][1];
    ctx.session.scopeEpoch++;
    expect(signal.aborted).toBe(true);
    release(question());
    await adding;
    expect(flow.pickerAdding.value).toBe(false);
    expect(flow.pickerSelected.value).toEqual([row]);
    expect(flow.draft.items).toHaveLength(0);

    ctx.questions.get.mockResolvedValueOnce(question());
    await flow.previewQuestion(row);
    expect(flow.pickerPreview.value?.id).toBe(row.id);
    ctx.session.principalKey = "other:teacher";
    expect(flow.pickerSelected.value).toEqual([]);
    expect(flow.pickerPreview.value).toBeNull();
  });
  it("关闭后重新打开选题不会被旧预览覆盖，换学科清除勾选", async () => {
    const flow = await newDraft();
    const first = summary(1), second = summary(2);
    flow.togglePicker(first, true);
    let release!: (record: ReturnType<typeof question>) => void;
    ctx.questions.get.mockReturnValueOnce(new Promise((resolve) => { release = resolve; }));
    const oldPreview = flow.previewQuestion(first);
    const signal: AbortSignal = ctx.questions.get.mock.calls[0][1];
    flow.closePickerPreview();
    expect(signal.aborted).toBe(true);
    ctx.questions.get.mockResolvedValueOnce(question(2));
    await flow.previewQuestion(second);
    release(question());
    await oldPreview;
    expect(flow.pickerPreviewLoading.value).toBe(false);
    expect(flow.pickerPreview.value?.id).toBe(second.id);

    expect(await flow.applyPaperInfo({ ...emptyBody(), subject: "数学" })).toBe(true);
    expect(flow.pickerSelected.value).toEqual([]);
    expect(flow.pickerPreview.value).toBeNull();
  });
  it("换科取消保持整卷，确认只清本地；编辑到new真实切换不携旧卷", async () => {
    const { flow } = await existing();
    flow.draft.items.push(itemFromQuestion(question(), "temp"));
    const info = { title: "修改卷头", subject: "数学", description: "修改说明" };
    ctx.confirm.mockRejectedValueOnce(new Error("cancel"));
    expect(await flow.applyPaperInfo(info)).toBe(false);
    expect(flow.draft).toMatchObject({ title: "试卷", subject: "科学", description: "" });
    expect(flow.draft.items).toHaveLength(1);
    expect(await flow.applyPaperInfo(info)).toBe(true);
    expect(flow.draft).toMatchObject(info);
    expect(flow.draft.items).toHaveLength(0);
    expect(ctx.api.update).not.toHaveBeenCalled();
    ctx.route.params = {}; ctx.route.path = "/live/teacher/papers/new"; await flush(); expect(flow.draft.title).toBe(""); expect(flow.draft.subject).toBe(""); expect(flow.effectiveId.value).toBe("");
  });
});
