import { beforeEach, afterEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { useLiveSession } from "../src/live/session";
import { usePaperApi } from "../src/live/papers/api";
import { assertPaperDetail, assertPaperSave, draftFromPaper, itemFromQuestion, newPaper, paperFilters, paperQuery, paperTotal, serializePaper, validatePaper } from "../src/live/papers/model";
import { newQuestion } from "../src/live/questions/model";
import type { CompleteQuestionDetail as QuestionDetail } from "../src/live/questions/types";
import type { PaperBody, PaperDetail, PaperDraft, PaperSaveResult } from "../src/live/papers/types";
const uuid = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const timestamp = "2026-11-10T10:00:00.123456Z";
function question(): QuestionDetail {
  const q = newQuestion("科学"); q.content.knowledgePointIds = [uuid(900)]; q.content.questionType = "essay"; q.content.options = []; q.content.stem = [{ type: "text", text: "题干" }]; q.content.referenceAnswer = "";
  return { ...q, id: uuid(1), status: "active", createdBy: uuid(2), createdAt: timestamp, updatedAt: timestamp, allowedActions: ["read", "edit", "archive"] };
}
function draft(): PaperDraft { return { title: "手工组卷", subject: "科学", description: "原样说明", items: [itemFromQuestion(question(), "client-1"), itemFromQuestion(question(), "client-2")] }; }
function result(body: PaperBody): PaperSaveResult {
  const items = body.items.map((item, i) => ({
    paperItemId: item.paperItemId ?? uuid(100 + i), sourceQuestionId: item.sourceQuestionId,
    order: item.order, score: item.score, content: structuredClone(item.content),
    ...(item.explanation === undefined ? {} : { explanation: item.explanation }),
  }));
  return { paper: { id: uuid(50), createdBy: uuid(2), ...body, items, status: "draft", createdAt: timestamp, updatedAt: timestamp, questionCount: items.length, fullScore: items.reduce((sum, i) => sum + Math.round(i.score * 100), 0) / 100, allowedActions: ["read", "edit", "copy", "archive", "delete"] }, itemIdMap: body.items.flatMap((item, i) => item.paperItemId === null ? [{ clientItemKey: item.clientItemKey, paperItemId: items[i]!.paperItemId }] : []) };
}
let fetchMock: ReturnType<typeof vi.fn>;
beforeEach(() => { setActivePinia(createPinia()); fetchMock = vi.fn(); vi.stubGlobal("fetch", fetchMock); });
afterEach(() => vi.unstubAllGlobals());
describe("试卷副本、分值与整卷请求", () => {
  it("空草稿合法；新建不继承筛选学科，列表默认全部状态", () => {
    const p = newPaper(); expect(p.subject).toBe(""); p.title = "空草稿"; p.subject = "科学"; expect(validatePaper(p)).toBe(""); expect(serializePaper(p).items).toEqual([]); expect(serializePaper(p).gradeLevel).toBeNull();
    expect(paperFilters({})).toEqual({ page: 1, pageSize: 20, keyword: "", status: "all", owner: "all" });
  });
  it("同来源加入两次是深拷贝，彼此和题库都独立", () => {
    const q = question(), one = itemFromQuestion(q, "one"), two = itemFromQuestion(q, "two");
    one.question.content.stem[0] = { type: "text", text: "卷内改题" };
    expect(two.question.content.stem).toEqual(q.content.stem); expect(one.sourceQuestionId).toBe(two.sourceQuestionId); expect(one.key).not.toBe(two.key);
  });
  it("新增项只带临时key；已有项用正式ID且保留null来源，移除与排序在同一完整请求", () => {
    const p = draft(); const saved = result(serializePaper(p)); const mapped = draftFromPaper(saved.paper);
    mapped.items[0]!.sourceQuestionId = null; mapped.items.reverse(); mapped.items.push(itemFromQuestion(question(), "new-third"));
    const body = serializePaper(mapped);
    expect(body.items.map((i) => i.order)).toEqual([1, 2, 3]); expect(body.items[0]).not.toHaveProperty("clientItemKey"); expect(body.items[1]!.sourceQuestionId).toBeNull(); expect(body.items[2]).toMatchObject({ paperItemId: null, clientItemKey: "new-third" });
    expect(body.items[0]).not.toHaveProperty("defaultScore"); expect(body.items[0]).not.toHaveProperty("key");
  });
  it("0.29按整数分累计且总分可超过单题最大值；原始非法分值不舍入", () => {
    const p = draft(); p.items[0]!.scoreInput = "0.29"; p.items[1]!.scoreInput = "0.29"; expect(paperTotal(p)).toBe(0.58); expect(validatePaper(p)).toBe("");
    p.items[0]!.scoreInput = "1.001"; expect(paperTotal(p)).toBeNull(); expect(validatePaper(p)).toContain("本卷分值");
    p.items.forEach((item) => item.scoreInput = "999999.99"); expect(paperTotal(p)).toBe(1999999.98); expect(validatePaper(p)).toBe("");
  });
  it("整卷可有超过四张图，每题只能四张；同ID复用不多计", () => {
    const p = draft(); p.items.forEach((item, index) => item.question.content.stem = [1, 2, 3, 4].map((n) => ({ type: "image", mediaId: uuid(index * 10 + n) })));
    expect(validatePaper(p)).toBe(""); p.items[1]!.question.content.stem.push({ type: "image", mediaId: uuid(15) }); expect(validatePaper(p)).toContain("第2题");
  });
  it("999题上限、学科一致、整卷2MiB独立于每题限制", () => {
    const p = draft(); p.items[0]!.question.content.subject = "数学"; expect(validatePaper(p)).toContain("学科");
    p.items = Array.from({ length: 1000 }, (_, i) => itemFromQuestion(question(), `key-${i}`)); expect(validatePaper(p)).toContain("999");
    p.items = Array.from({ length: 50 }, (_, i) => { const item = itemFromQuestion(question(), `key-${i}`); item.question.content.stem = [{ type: "text", text: "a".repeat(45000) }]; return item; }); expect(validatePaper(p)).toContain("整卷内容超过2MiB");
  });
  it("列表筛选与预览页、当前题目位置互相独立", () => {
    const filters = paperFilters({ page: "3", pageSize: "50", keyword: "复习", status: "locked", subject: "科学", previewId: uuid(3), itemId: "temp", previewPage: "7" });
    expect(paperQuery(filters)).toEqual({ page: "3", pageSize: "50", keyword: "复习", status: "locked", subject: "科学", owner: "all" }); expect(paperFilters(paperQuery(filters))).toEqual(filters);
  });
});
describe("完整保存结果先核验再建立基线", () => {
  it("卷内解析原样读写，省略不覆盖，清除兼容省略响应", () => {
    const draftPaper = draft();
    const text = "先读图，\n再核对选项。";
    expect(serializePaper(draftPaper).items[0]).not.toHaveProperty("explanation");
    draftPaper.items[0]!.explanation = text;
    const body = serializePaper(draftPaper);
    expect(body.items[0]!.explanation).toBe(text);
    expect(body.items[0]!.content).not.toHaveProperty("explanation");
    const saved = result(body);
    assertPaperSave(saved, body);
    const loaded = draftFromPaper(saved.paper);
    expect(loaded.items[0]!.explanation).toBe(text);
    delete loaded.items[0]!.explanation;
    const omitted = serializePaper(loaded);
    const retained = result(omitted);
    retained.paper.items[0]!.explanation = text;
    expect(() => assertPaperSave(retained, omitted)).not.toThrow();

    loaded.items[0]!.explanation = "";
    const cleared = serializePaper(loaded);
    expect(cleared.items[0]!.explanation).toBe("");
    const unchanged = result(cleared);
    unchanged.paper.items[0]!.explanation = text;
    expect(() => assertPaperSave(unchanged, cleared)).toThrow("响应不完整");
    const empty = result(cleared);
    delete empty.paper.items[0]!.explanation;
    expect(() => assertPaperSave(empty, cleared)).not.toThrow();
  });
  it("题目解析不进入卷面内容，卷上另写的解析也不提交", () => {
    const draftPaper = draft();
    draftPaper.items[0]!.question.content.explanation = "题目解析";
    draftPaper.items[0]!.explanation = "卷上解析";
    const owned = serializePaper(draftPaper);
    expect(owned.items[0]!.content).not.toHaveProperty("explanation");
    expect(owned.items[0]).not.toHaveProperty("explanation");
    draftPaper.items[0]!.question.content.explanation = "  ";
    draftPaper.items[0]!.explanationFromQuestion = true;
    draftPaper.items[0]!.explanation = "冻结解析";
    const locked = serializePaper(draftPaper);
    expect(locked.items[0]).not.toHaveProperty("explanation");
    expect(locked.items[0]!.content).not.toHaveProperty("explanation");
  });
  it("映射恰好覆盖所有新增项；同来源必须得到不同正式ID", () => {
    const body = serializePaper(draft()), value = result(body); expect(() => assertPaperSave(value, body)).not.toThrow();
    value.itemIdMap.pop(); expect(() => assertPaperSave(value, body)).toThrow("响应不完整");
    const duplicate = result(body); duplicate.itemIdMap[1]!.paperItemId = duplicate.itemIdMap[0]!.paperItemId; expect(() => assertPaperSave(duplicate, body)).toThrow();
  });
  it("属性顺序和图片空alt默认值不构成冲突；内容、来源或正式编号变化必须拒绝", () => {
    const p = draft(); p.items[0]!.question.content.stem = [{ type: "image", mediaId: uuid(9) }]; const body = serializePaper(p), value = result(body);
    value.paper.items[0]!.content.stem = [{ alt: "", mediaId: uuid(9), type: "image" }]; expect(() => assertPaperSave(value, body)).not.toThrow();
    value.paper.items[0]!.sourceQuestionId = uuid(88); expect(() => assertPaperSave(value, body)).toThrow();
    const changed = result(body); changed.paper.items[0]!.content.rubric = "被替换"; expect(() => assertPaperSave(changed, body)).toThrow();
  });
  it("应用新ID后第二次保存不再带临时映射，选中项的内部key可稳定保留", () => {
    const original = draft(), body = serializePaper(original), value = result(body); const keys = new Map(value.itemIdMap.map((m) => [m.paperItemId, m.clientItemKey]));
    const after = draftFromPaper(value.paper, keys); expect(after.items.map((i) => i.key)).toEqual(original.items.map((i) => i.key));
    const next = serializePaper(after); expect(next.items.every((i) => i.paperItemId !== null && !("clientItemKey" in i))).toBe(true); expect(() => assertPaperSave(result(next), next, value.paper.id)).not.toThrow();
  });
  it("合法大总分不因浮点表示误差拒绝，错总分和非连续题序仍拒绝", () => {
    const p = draft(); p.items = Array.from({ length: 135 }, (_, i) => ({ ...itemFromQuestion(question(), `large-${i}`), scoreInput: i === 134 ? "217729.36" : "999999.99" }));
    const value = result(serializePaper(p)); expect(value.paper.fullScore).toBe(134217728.02); expect(() => assertPaperDetail(value.paper)).not.toThrow();
    value.paper.fullScore += 1; expect(() => assertPaperDetail(value.paper)).toThrow(); value.paper.fullScore -= 1; value.paper.items[0]!.order = 2; expect(() => assertPaperDetail(value.paper)).toThrow();
  });
});
describe("试卷HTTP边界", () => {
  async function ready() {
    const auth = { authenticated: true, user: { id: uuid(2), role: "teacher", name: "教师", loginName: "teacher", status: "active", updatedAt: timestamp, identityNumber: null, currentClass: null }, csrfToken: "t".repeat(43), serverTime: timestamp, session: { authenticatedAt: timestamp, lastSeenAt: timestamp, idleExpiresAt: timestamp, absoluteExpiresAt: timestamp } };
    fetchMock.mockResolvedValueOnce(new Response(JSON.stringify(auth))); await useLiveSession().refresh(); return usePaperApi();
  }
  it("DELETE没有body和Content-Type，原样微秒令牌放query且附CSRF", async () => {
    const api = await ready(); fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({ paperId: uuid(50), deleted: true }))); await api.remove(uuid(50), timestamp);
    const [url, options] = fetchMock.mock.calls[1]!; expect(new URL(url, "http://local").searchParams.get("expectedUpdatedAt")).toBe(timestamp); expect(options.method).toBe("DELETE"); expect(options.body).toBeUndefined(); expect(options.headers.has("Content-Type")).toBe(false); expect(options.headers.get("X-CSRF-Token")).toBe("t".repeat(43));
  });
  it("PUT完整保存并绑定旧令牌，409不重发且不采用错误里的currentUpdatedAt", async () => {
    const api = await ready(), body = serializePaper(draft()); fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({ error: { code: "UPDATE_CONFLICT", message: "conflict", currentUpdatedAt: "newer" } }), { status: 409 }));
    await expect(api.update(uuid(50), body, timestamp)).rejects.toMatchObject({ code: "UPDATE_CONFLICT" }); expect(JSON.parse(fetchMock.mock.calls[1]![1].body)).toEqual({ ...body, expectedUpdatedAt: timestamp }); expect(fetchMock).toHaveBeenCalledTimes(2);
  });
  it("归档只送archived，复制返回详情无map；5xx创建绝不自动重发", async () => {
    const api = await ready(); fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({}))); await api.archive(uuid(50), timestamp); expect(JSON.parse(fetchMock.mock.calls[1]![1].body)).toEqual({ status: "archived", expectedUpdatedAt: timestamp });
    fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({ error: { code: "DEPENDENCY_UNAVAILABLE", message: "unknown" } }), { status: 503 })); await expect(api.create(serializePaper(draft()))).rejects.toMatchObject({ code: "DEPENDENCY_UNAVAILABLE" }); expect(fetchMock).toHaveBeenCalledTimes(3);
  });
});
