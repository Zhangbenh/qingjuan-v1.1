import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { effectScope, nextTick, reactive, type EffectScope } from "vue";
import { LiveApiError } from "../src/live/http";
import { newQuestion } from "../src/live/questions/model";
import { itemFromQuestion, serializePaper } from "../src/live/papers/model";
import { giveToAutoPreferUsable, paperKnowledgeCounts, paperStepState, takeFromLargestAuto } from "../src/live/papers/counts";
import { allocationNotice, applyScopeTick, assemblyCatalogLessons, collapsedScopeTags, defaultAssemblyPointIds, pointsFromCheckedKeys, scopeBoxLabel, scopeSummary, stickyCapacityNotice, stickyTotalRaisedNotice } from "../src/live/papers/scope-selection";
import type { DraftPaperItem, PaperBody, PaperSaveResult } from "../src/live/papers/types";
import type { KnowledgeNode } from "../src/live/knowledge/types";

const ctx = vi.hoisted(() => ({
  route: {} as any, historyState: {} as Record<string, unknown>, session: {} as any,
  api: {} as any, questions: {} as any, knowledge: {} as any, replace: vi.fn(), push: vi.fn(), confirm: vi.fn(), allow: vi.fn(),
}));
vi.mock("vue-router", () => ({ useRoute: () => ctx.route, useRouter: () => ({ replace: ctx.replace, push: ctx.push, options: { history: { state: ctx.historyState } } }), onBeforeRouteUpdate: vi.fn() }));
vi.mock("element-plus", () => ({ ElMessageBox: { confirm: ctx.confirm } }));
vi.mock("../src/live/session", () => ({ useLiveSession: () => ctx.session }));
vi.mock("../src/live/papers/api", () => ({ usePaperApi: () => ctx.api }));
vi.mock("../src/live/questions/api", () => ({ useQuestionApi: () => ctx.questions }));
vi.mock("../src/live/knowledge/api", () => ({ useKnowledgeApi: () => ctx.knowledge }));
vi.mock("../src/live/questions/image-validation", () => ({ validateImageFile: vi.fn() }));
vi.mock("../src/live/roster/draft-guard", () => ({ useDraftGuard: () => ({ allow: ctx.allow, pending: { value: false }, visible: { value: false }, settle: vi.fn() }) }));

import { usePaperEditor } from "../src/live/papers/editor-flow";
import { useAutoAssembly } from "../src/live/papers/auto-assembly-flow";
import { useQuestionBankBrowser } from "../src/live/questions/bank-browser-flow";

const uuid = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const time = "2026-11-10T10:00:00.123456Z";

function node(partial: Partial<KnowledgeNode> & Pick<KnowledgeNode, "id" | "nodeType" | "name">): KnowledgeNode {
  return { parentId: null, status: "active", sortOrder: 1, effectiveActive: true, selectable: true, ...partial };
}
function question(n = 1) {
  const q = newQuestion("科学");
  q.content.knowledgePointIds = [uuid(900)];
  q.content.questionType = "essay";
  q.content.options = [];
  q.content.stem = [{ type: "text", text: `来源题${n}` }];
  q.content.knowledgeGroups = {
    books: [node({ id: uuid(10), nodeType: "book", name: "五年级科学上册", gradeLevel: 5, subject: "科学", sortOrder: 1 })],
    units: [node({ id: uuid(11), nodeType: "unit", name: "第一单元", parentId: uuid(10), sortOrder: 2 })],
    lessons: [node({ id: uuid(n === 2 ? 14 : 12), nodeType: "lesson", name: n === 2 ? "第二课" : "第一课", parentId: uuid(11), sortOrder: n === 2 ? 2 : 1 })],
    points: [node({ id: uuid(900), nodeType: "point", name: "观察", parentId: uuid(12) })],
  };
  return { ...q, id: uuid(n), status: "active" as const, createdBy: uuid(2), createdAt: time, updatedAt: time, allowedActions: ["read" as const] };
}
function record(body: PaperBody, id = uuid(50)): PaperSaveResult {
  const items = body.items.map((item, i) => ({ ...item, paperItemId: item.paperItemId ?? uuid(100 + i) }));
  return { paper: { ...body, items, id, createdBy: uuid(2), status: "draft", questionCount: items.length, fullScore: items.reduce((s, i) => s + Math.round(i.score * 100), 0) / 100, createdAt: time, updatedAt: time, allowedActions: ["read", "edit", "copy", "archive", "delete"] }, itemIdMap: body.items.flatMap((item, i) => item.paperItemId === null ? [{ clientItemKey: item.clientItemKey, paperItemId: items[i]!.paperItemId }] : []) };
}
function drawnItem(id: number, point: KnowledgeNode, lesson: KnowledgeNode, unit: KnowledgeNode, stem: string) {
  return {
    questionId: uuid(id), pointId: point.id, pointName: point.name, lessonId: lesson.id, lessonName: lesson.name, unitId: unit.id, unitName: unit.name,
    questionType: "single", stemPreview: stem, defaultScore: 2, recentlyUsed: id === 1 ? { paperId: uuid(70), paperTitle: "上周练习" } : null,
    face: { stem: [{ type: "text" as const, text: stem }], options: [{ id: "A", content: [{ type: "text" as const, text: "甲" }] }, { id: "B", content: [{ type: "text" as const, text: "乙" }] }], blankCount: 0, truncated: false },
    stem: [{ type: "text" as const, text: stem }],
    options: [{ id: "A", content: [{ type: "text" as const, text: "甲" }] }, { id: "B", content: [{ type: "text" as const, text: "乙" }] }],
    blankCount: 0, referenceAnswer: "A", rubric: "", explanation: "因为观察",
  };
}

const book = node({ id: uuid(10), nodeType: "book", name: "五年级科学上册", subject: "科学", gradeLevel: 5, sortOrder: 1 });
const unit1 = node({ id: uuid(11), nodeType: "unit", name: "第一单元", parentId: book.id, sortOrder: 1 });
const unit2 = node({ id: uuid(21), nodeType: "unit", name: "第二单元", parentId: book.id, sortOrder: 2 });
const lesson1 = node({ id: uuid(12), nodeType: "lesson", name: "第一课", parentId: unit1.id, sortOrder: 1 });
const lesson2 = node({ id: uuid(13), nodeType: "lesson", name: "第二课", parentId: unit1.id, sortOrder: 2 });
const lesson3 = node({ id: uuid(22), nodeType: "lesson", name: "第三课", parentId: unit2.id, sortOrder: 1 });
const inactiveLesson = node({ id: uuid(23), nodeType: "lesson", name: "停用课", parentId: unit2.id, sortOrder: 2, status: "inactive", effectiveActive: false });
const point1 = node({ id: uuid(15), nodeType: "point", name: "观察", parentId: lesson1.id, sortOrder: 1 });
const point2 = node({ id: uuid(16), nodeType: "point", name: "控制变量", parentId: lesson2.id, sortOrder: 1 });
const point3 = node({ id: uuid(24), nodeType: "point", name: "第三课点", parentId: lesson3.id, sortOrder: 1 });
const inactivePoint = node({ id: uuid(25), nodeType: "point", name: "停用点", parentId: inactiveLesson.id, sortOrder: 1, status: "inactive", effectiveActive: false });
const catalog = [book, unit1, unit2, lesson1, lesson2, lesson3, inactiveLesson, point1, point2, point3, inactivePoint];

let scope: EffectScope;
beforeEach(() => {
  vi.spyOn(console, "warn").mockImplementation(() => {});
  ctx.confirm.mockReset().mockResolvedValue(true);
  ctx.allow.mockReset().mockResolvedValue(true);
  ctx.replace.mockReset().mockResolvedValue(undefined);
  ctx.push.mockReset().mockResolvedValue(undefined);
  ctx.route = reactive({ params: {} as Record<string, string>, query: {} as Record<string, string>, path: "/live/teacher/papers/new", fullPath: "/live/teacher/papers/new" });
  ctx.session = reactive({ principalKey: "teacher:teacher", user: { id: "teacher" }, scopeEpoch: 1, checking: false, busy: false, error: "", state: { authenticated: true } });
  ctx.api = { get: vi.fn(), create: vi.fn(), update: vi.fn(), copy: vi.fn(), archive: vi.fn(), remove: vi.fn(), assemblyScope: vi.fn(), assemblyDraw: vi.fn(), assemblyMastery: vi.fn() };
  ctx.questions = { get: vi.fn(), upload: vi.fn(), list: vi.fn(), catalog: vi.fn() };
  ctx.knowledge = { list: vi.fn() };
  ctx.historyState = {};
  scope = effectScope();
});
afterEach(() => { scope.stop(); vi.restoreAllMocks(); vi.useRealTimers(); });
async function flush() { await Promise.resolve(); await Promise.resolve(); await nextTick(); }
function deferred<T>() { let resolve!: (value: T) => void; const promise = new Promise<T>((yes) => { resolve = yes; }); return { promise, resolve }; }

describe("组卷统计、步骤和自动组卷", () => {
  it("同一题关联两课不增加总题数，单元课时按目录顺序排列", () => {
    const first = itemFromQuestion(question(1), "one");
    const second = itemFromQuestion(question(2), "two");
    second.question.content.knowledgeGroups!.units = [node({ id: uuid(21), nodeType: "unit", name: "第二单元", parentId: uuid(10), sortOrder: 1 })];
    second.question.content.knowledgeGroups!.lessons = [node({ id: uuid(14), nodeType: "lesson", name: "第二课", parentId: uuid(21), sortOrder: 1 })];
    first.question.content.knowledgeGroups!.units[0]!.sortOrder = 2;
    const counts = paperKnowledgeCounts([first, second] as DraftPaperItem[]);
    expect(counts.totalQuestions).toBe(2);
    expect(counts.units.map((row) => row.name)).toEqual(["第二单元", "第一单元"]);
    expect(counts.lessons.map((row) => row.name)).toEqual(["第二课", "第一课"]);
    expect(paperStepState({ itemCount: 0, dirty: true, isNew: true, saved: false, published: false }).find((step) => step.current)?.label).toBe("选题");
  });

  it("勾选单元会带上可用知识点，取消一点后单元为部分选中，跨单元只统计已勾选知识点", () => {
    const map = new Map(catalog.map((item) => [item.id, item]));
    expect(applyScopeTick([], unit1.id, true, map)).toEqual([point1.id, point2.id]);
    expect(applyScopeTick([], lesson1.id, true, map)).toEqual([point1.id]);
    expect(pointsFromCheckedKeys([unit1.id, inactiveLesson.id, inactivePoint.id], map)).toEqual([point1.id, point2.id]);
    const partial = applyScopeTick([point1.id, point2.id], point2.id, false, map);
    expect(partial).toEqual([point1.id]);
    const mixed = applyScopeTick(applyScopeTick([], unit1.id, true, map), unit2.id, true, map);
    const afterPartial = applyScopeTick(mixed, point2.id, false, map);
    expect(afterPartial).toEqual([point1.id, point3.id]);
    expect(collapsedScopeTags([point1.id, point2.id], map)).toEqual([{ id: unit1.id, label: "第一单元", kind: "unit" }]);
    expect(scopeBoxLabel([point1.id, point2.id, point3.id], map)).toBe("五年级科学上册");
    expect(scopeBoxLabel([point1.id, point3.id], map)).toBe("五年级科学上册（2/3知识点）");
    expect(scopeBoxLabel([], map)).toBe("");
    const otherBook = node({ id: uuid(40), nodeType: "book", name: "六年级科学上册", subject: "科学", gradeLevel: 6, sortOrder: 2 });
    const otherUnit = node({ id: uuid(41), nodeType: "unit", name: "第三单元", parentId: otherBook.id, sortOrder: 1 });
    const otherLesson = node({ id: uuid(42), nodeType: "lesson", name: "第四课", parentId: otherUnit.id, sortOrder: 1 });
    const otherPoint = node({ id: uuid(43), nodeType: "point", name: "第四课点", parentId: otherLesson.id, sortOrder: 1 });
    const twoBooks = new Map([...catalog, otherBook, otherUnit, otherLesson, otherPoint].map((item) => [item.id, item]));
    expect(scopeBoxLabel([point1.id, otherPoint.id], twoBooks)).toBe("五年级科学上册等2册（2/4知识点）");
    expect(scopeSummary(afterPartial, map, 12)).toContain("含部分选中");
    expect(scopeSummary(afterPartial, map, 12)).toContain("2 个知识点");
    const lessonWithEmpty = node({ id: uuid(17), nodeType: "point", name: "暂无题", parentId: lesson1.id, sortOrder: 2 });
    const withEmpty = new Map([...catalog, lessonWithEmpty].map((item) => [item.id, item]));
    expect(scopeSummary([point1.id, point2.id, point3.id], withEmpty, 12)).toBe("已选 2 个单元、3 个知识点，可用 12 道题");
    expect(allocationNotice(
      [{ pointId: point1.id, pointName: "观察", unitName: "第一单元", usableCount: 4 }, { pointId: point3.id, pointName: "第三课点", unitName: "第二单元", usableCount: 1 }, { pointId: inactivePoint.id, pointName: "空点", unitName: "第二单元", usableCount: 0 }],
      { [point1.id]: 1, [point3.id]: 0, [inactivePoint.id]: 0 },
      1,
    )).toBe("1个知识点暂无可用题。1个知识点未分到，至少需要2道");
    expect(allocationNotice(
      [{ pointId: point1.id, pointName: "观察", unitName: "第一单元", usableCount: 4 }, { pointId: point3.id, pointName: "第三课点", unitName: "第二单元", usableCount: 1 }],
      { [point1.id]: 1, [point3.id]: 0 },
      1,
    )).toBe("1个知识点未分到，至少需要2道");
    const many = Array.from({ length: 5 }, (_, index) => ({ pointId: uuid(30 + index), pointName: `点${index + 1}`, unitName: "微小世界", usableCount: 2 }));
    expect(allocationNotice(many, Object.fromEntries(many.map((point, index) => [point.pointId, index === 0 ? 1 : 0])), 1)).toBe("4个知识点未分到，至少需要5道");
  });

  it("组卷题库请求会带上最近用过标记，勾选隐藏后真正改查询参数", async () => {
    vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => { callback(0); return 1; });
    ctx.knowledge.list.mockResolvedValue({ items: catalog, permissions: { canManage: false } });
    ctx.questions.catalog.mockResolvedValue({ pointIds: [] });
    ctx.questions.list.mockResolvedValue({ items: [], page: 1, pageSize: 20, total: 0 });
    const browser = scope.run(() => useQuestionBankBrowser("科学", { gradeLevel: () => 5, exceptPaperId: () => "" }))!;
    await flush();
    await browser.loadCatalog();
    await flush();
    browser.hideRecentlyUsed.value = true;
    await browser.submit();
    await flush();
    expect(ctx.questions.list).toHaveBeenCalled();
    const last = ctx.questions.list.mock.calls.at(-1)?.[0];
    expect(last.includeRecentlyUsed).toBe(true);
    expect(last.hideRecentlyUsed).toBe(true);
    expect(last.exceptPaperId).toBeUndefined();
  });

  it("关闭自动组卷不改试卷，锁定后返回设置再抽仍保留锁定题", async () => {
    ctx.historyState.qingjuanNewPaper = { title: "科学练习", subject: "科学", description: "", gradeLevel: 5 };
    ctx.historyState.qingjuanNewPaperOwner = ctx.session.principalKey;
    const editor = scope.run(usePaperEditor)!;
    ctx.knowledge.list.mockResolvedValue({ items: catalog, permissions: { canManage: false } });
    ctx.api.assemblyScope.mockImplementation(async (body: { totalCount?: number | null; pointIds: string[] }) => ({
      usableCount: 3, maxCount: 3,
      points: body.pointIds.map((lessonId) => ({ pointId: lessonId, pointName: lessonId === point1.id ? lesson1.name : lesson2.name, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 3 })),
      allocation: body.totalCount ? body.pointIds.map((lessonId, index) => ({ pointId: lessonId, count: index === 0 ? 2 : 0 })) : null,
    }));
    const drawn = [drawnItem(1, point1, lesson1, unit1, "来源题1"), drawnItem(2, point1, lesson1, unit1, "来源题2")];
    ctx.api.assemblyDraw.mockResolvedValue({ items: drawn, total: 2 });

    const flow = scope.run(() => useAutoAssembly({
      subject: () => "科学",
      gradeLevel: () => 5,
      paperId: () => "",
      excludeIds: () => editor.draft.items.map((item) => item.sourceQuestionId!).filter(Boolean),
    }))!;
    await flow.openDrawer();
    flow.setPointIds([point1.id]);
    flow.setTotalCount(2);
    await flow.refreshScope();
    await flush();
    await flow.startDraw();
    expect(ctx.api.assemblyDraw).toHaveBeenLastCalledWith(expect.objectContaining({ pointCounts: [{ pointId: point1.id, count: 2 }], lockedQuestions: [] }), expect.any(AbortSignal));
    expect(flow.step.value).toBe("preview");
    flow.toggleLock(uuid(1));
    flow.backToSettings();
    await flow.startDraw();
    expect(ctx.api.assemblyDraw).toHaveBeenLastCalledWith(expect.objectContaining({ lockedQuestions: [{ questionId: uuid(1), pointId: point1.id }] }), expect.any(AbortSignal));
    expect(flow.locked.value.has(uuid(1))).toBe(true);

    ctx.api.assemblyDraw.mockResolvedValueOnce({ items: [{ ...drawn[1], questionId: uuid(3), stemPreview: "来源题3", stem: [{ type: "text", text: "来源题3" }] }, drawn[0]], total: 2 });
    await flow.swap(drawn[1]!);
    expect(flow.drawn.value.map((item) => item.questionId)).toEqual([uuid(1), uuid(3)]);
    ctx.api.assemblyDraw.mockResolvedValueOnce({ items: drawn, total: 2 });
    await flow.redraw();
    expect(ctx.api.assemblyDraw).toHaveBeenLastCalledWith(expect.objectContaining({ lockedQuestions: [{ questionId: uuid(1), pointId: point1.id }] }), expect.any(AbortSignal));
    flow.setPointIds([point2.id]);
    expect(flow.notice.value).toContain("来源题1");
    expect(flow.locked.value.has(uuid(1))).toBe(false);

    flow.close();
    expect(editor.draft.items).toHaveLength(0);
    ctx.questions.get.mockImplementation((id: string) => Promise.resolve(question(Number(id.slice(-12)))));
    await editor.addAssembled(drawn, "3");
    expect(editor.draft.items.map((item) => item.sourceQuestionId)).toEqual([uuid(1), uuid(2)]);
    const saved = record(serializePaper(editor.draft));
    ctx.api.create.mockResolvedValue(saved);
    expect(await editor.save(false)).toBe(true);
  });

  it("回到预览不重新抽题，改回抽题设置后可以再看原预览", async () => {
    ctx.knowledge.list.mockResolvedValue({ items: catalog, permissions: { canManage: false } });
    ctx.api.assemblyScope.mockImplementation(async (body: { totalCount?: number | null; pointIds: string[]; pointCounts?: { pointId: string; count: number }[] }) => ({
      usableCount: 6, maxCount: 6,
      points: body.pointIds.map((lessonId) => ({ pointId: lessonId, pointName: lessonId === point1.id ? lesson1.name : lesson2.name, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 3 })),
      allocation: body.pointCounts ?? (body.totalCount ? body.pointIds.map((lessonId, index) => ({ pointId: lessonId, count: index === 0 ? Math.min(2, body.totalCount ?? 0) : Math.max(0, (body.totalCount ?? 0) - 2) })) : null),
    }));
    const drawn = [drawnItem(1, point1, lesson1, unit1, "来源题1"), drawnItem(2, point2, lesson2, unit1, "来源题2")];
    ctx.api.assemblyDraw.mockResolvedValue({ items: drawn, total: 2 });
    const flow = scope.run(() => useAutoAssembly({ subject: () => "科学", gradeLevel: () => 5, paperId: () => "", excludeIds: () => [] }))!;
    await flow.openDrawer();
    expect(flow.pointIds.value).toEqual(defaultAssemblyPointIds(catalog, "科学", 5));
    expect(assemblyCatalogLessons(catalog, "科学", 5).map((item) => item.lessonName)).toEqual(["第一课", "第二课", "第三课"]);
    expect(flow.canReturnToPreview.value).toBe(false);
    flow.setPointIds([point1.id]);
    await flow.refreshScope();
    await flow.includePoint(point2.id);
    expect(flow.pointIds.value).toEqual([point1.id, point2.id]);
    expect(flow.scopePoints.value.map((item) => item.pointId).sort()).toEqual([point1.id, point2.id].sort());
    flow.setPointCount(point2.id, 0);
    expect(flow.pointIds.value).toEqual([point1.id, point2.id]);
    expect(flow.pointCounts.value[point2.id]).toBe(0);
    flow.setPointIds([point1.id, point2.id]);
    flow.setTotalCount(2);
    await flow.refreshScope();
    await flush();
    await flow.startDraw();
    flow.toggleLock(uuid(1));
    const order = flow.drawn.value.map((item) => item.questionId);
    const draws = ctx.api.assemblyDraw.mock.calls.length;
    flow.backToSettings();
    expect(flow.step.value).toBe("settings");
    expect(flow.canReturnToPreview.value).toBe(true);
    flow.scoreEach.value = "3";
    expect(flow.canReturnToPreview.value).toBe(true);
    flow.showPreview();
    expect(flow.step.value).toBe("preview");
    expect(flow.drawn.value.map((item) => item.questionId)).toEqual(order);
    expect(flow.locked.value.has(uuid(1))).toBe(true);
    expect(flow.scoreEach.value).toBe("3");
    expect(ctx.api.assemblyDraw.mock.calls.length).toBe(draws);
    flow.backToSettings();
    flow.setPointCount(point1.id, 1);
    expect(flow.canReturnToPreview.value).toBe(false);
    flow.showPreview();
    expect(flow.step.value).toBe("settings");
    flow.setPointCount(point1.id, 2);
    await flow.refreshScope(true);
    expect(flow.pointCounts.value[point1.id]).toBe(2);
    expect(flow.pointCounts.value[point2.id]).toBe(0);
    expect(flow.canReturnToPreview.value).toBe(true);
    flow.showPreview();
    expect(flow.drawn.value.map((item) => item.questionId)).toEqual(order);
    expect(ctx.api.assemblyDraw.mock.calls.length).toBe(draws);
  });

  it("抽出的题目按教材课时顺序排列，锁定重抽和更换不打乱课内位置", async () => {
    const book2 = node({ id: uuid(30), nodeType: "book", name: "六年级科学上册", subject: "科学", gradeLevel: 6, sortOrder: 2 });
    const unit3 = node({ id: uuid(31), nodeType: "unit", name: "地球表面的变化", parentId: book2.id, sortOrder: 1 });
    const lesson2 = node({ id: uuid(32), nodeType: "lesson", name: "第2课", parentId: unit1.id, sortOrder: 1 });
    const lesson10 = node({ id: uuid(33), nodeType: "lesson", name: "第10课", parentId: unit1.id, sortOrder: 2 });
    const lessonEarth = node({ id: uuid(34), nodeType: "lesson", name: "第4课", parentId: unit3.id, sortOrder: 1 });
    const pointOrder2 = node({ id: uuid(35), nodeType: "point", name: "第2课点", parentId: lesson2.id, sortOrder: 1 });
    const point10 = node({ id: uuid(36), nodeType: "point", name: "第10课点", parentId: lesson10.id, sortOrder: 1 });
    const pointEarth = node({ id: uuid(37), nodeType: "point", name: "地表点", parentId: lessonEarth.id, sortOrder: 1 });
    const lessons = [
      { pointId: pointOrder2.id, pointName: pointOrder2.name, lessonId: lesson2.id, lessonName: lesson2.name, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 3 },
      { pointId: point10.id, pointName: point10.name, lessonId: lesson10.id, lessonName: lesson10.name, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 3 },
      { pointId: point3.id, pointName: point3.name, lessonId: lesson3.id, lessonName: lesson3.name, unitId: unit2.id, unitName: unit2.name, bookId: book.id, bookName: book.name, usableCount: 3 },
      { pointId: pointEarth.id, pointName: pointEarth.name, lessonId: lessonEarth.id, lessonName: lessonEarth.name, unitId: unit3.id, unitName: unit3.name, bookId: book2.id, bookName: book2.name, usableCount: 3 },
    ];
    ctx.knowledge.list.mockResolvedValue({ items: [...catalog, book2, unit3, lesson2, lesson10, lessonEarth, pointOrder2, point10, pointEarth], permissions: { canManage: false } });
    ctx.api.assemblyScope.mockImplementation(async (body: { pointIds: string[]; totalCount?: number | null }) => ({
      usableCount: 12, maxCount: 12,
      points: lessons.filter((lesson) => body.pointIds.includes(lesson.pointId)),
      allocation: body.totalCount ? body.pointIds.map((lessonId) => ({ pointId: lessonId, count: 1 })) : null,
    }));
    const q2 = drawnItem(2, pointOrder2, lesson2, unit1, "第二课题");
    const q10 = drawnItem(10, point10, lesson10, unit1, "第十课题");
    const q3 = drawnItem(3, point3, lesson3, unit2, "第三课题");
    const qEarth = drawnItem(4, pointEarth, lessonEarth, unit3, "地表题");
    const q2b = drawnItem(12, pointOrder2, lesson2, unit1, "第二课新题");
    const q10b = drawnItem(11, point10, lesson10, unit1, "第十课新题");
    ctx.api.assemblyDraw.mockResolvedValueOnce({ items: [qEarth, q3, q10, q2], total: 4 });
    const flow = scope.run(() => useAutoAssembly({ subject: () => "科学", gradeLevel: () => 5, paperId: () => "", excludeIds: () => [] }))!;
    await flow.openDrawer();
    flow.setPointIds(lessons.map((lesson) => lesson.pointId));
    flow.setTotalCount(4);
    await flow.refreshScope();
    await flow.startDraw();
    expect(flow.drawn.value.map((item) => item.lessonName)).toEqual(["第2课", "第10课", "第三课", "第4课"]);
    expect(flow.drawn.value.map((item) => item.questionId)).toEqual([q2.questionId, q10.questionId, q3.questionId, qEarth.questionId]);

    flow.toggleLock(q2.questionId);
    ctx.api.assemblyDraw.mockResolvedValueOnce({ items: [qEarth, q10b, q2, q2b], total: 4 });
    await flow.redraw();
    expect(flow.drawn.value.map((item) => item.lessonName)).toEqual(["第2课", "第2课", "第10课", "第4课"]);
    expect(flow.drawn.value[0]?.questionId).toBe(q2.questionId);
    expect(flow.locked.value.has(q2.questionId)).toBe(true);
    expect(flow.drawn.value.filter((item) => item.pointId === pointOrder2.id).map((item) => item.questionId)).toEqual([q2.questionId, q2b.questionId]);

    const beforeSwap = flow.drawn.value.map((item) => item.questionId);
    const swapIndex = beforeSwap.indexOf(q10b.questionId);
    ctx.api.assemblyDraw.mockResolvedValueOnce({ items: [qEarth, drawnItem(13, point10, lesson10, unit1, "第十课替换"), q2, q2b], total: 4 });
    await flow.swap(q10b);
    expect(flow.drawn.value.map((item) => item.questionId)[swapIndex]).toBe(uuid(13));
    expect(flow.drawn.value.map((item) => item.questionId).filter((id) => id !== uuid(13))).toEqual(beforeSwap.filter((id) => id !== q10b.questionId));

    ctx.historyState.qingjuanNewPaper = { title: "科学练习", subject: "科学", description: "", gradeLevel: 5 };
    ctx.historyState.qingjuanNewPaperOwner = ctx.session.principalKey;
    const editor = scope.run(usePaperEditor)!;
    ctx.questions.get.mockImplementation((id: string) => Promise.resolve(question(Number(id.slice(-12)))));
    await editor.addAssembled([drawnItem(1, point1, lesson1, unit1, "原有题")], "2");
    await editor.addAssembled(flow.drawn.value, "2");
    expect(editor.draft.items.map((item) => item.sourceQuestionId)).toEqual([uuid(1), ...flow.drawn.value.map((item) => item.questionId)]);
  });

  it("修改一课时题数会同步总数，过期范围响应不会覆盖当前课时", async () => {
    ctx.knowledge.list.mockResolvedValue({ items: catalog, permissions: { canManage: false } });
    const first = deferred<any>();
    ctx.api.assemblyScope.mockImplementation(async (body: { pointIds: string[]; totalCount?: number | null }) => ({
      usableCount: body.pointIds.length, maxCount: body.pointIds.length,
      points: body.pointIds.map((lessonId) => ({ pointId: lessonId, pointName: lessonId, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 2 })),
      allocation: body.totalCount ? body.pointIds.map((lessonId) => ({ pointId: lessonId, count: 1 })) : null,
    }));
    const flow = scope.run(() => useAutoAssembly({ subject: () => "科学", gradeLevel: () => 5, paperId: () => "", excludeIds: () => [] }))!;
    await flow.openDrawer();
    ctx.api.assemblyScope.mockImplementationOnce(() => first.promise);
    flow.setPointIds([point1.id]);
    await flush();
    flow.setPointIds([point1.id, point2.id]);
    await flush();
    first.resolve({
      usableCount: 9, maxCount: 9,
      points: [{ pointId: point1.id, pointName: point1.name, lessonId: lesson1.id, lessonName: lesson1.name, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 9 }],
      allocation: null,
    });
    await flush();
    await flow.refreshScope();
    expect(flow.scopePoints.value.map((item) => item.pointId).sort()).toEqual([point1.id, point2.id].sort());
    expect(flow.usableCount.value).toBe(2);
    vi.useFakeTimers();
    flow.scopePoints.value = [
      { pointId: point1.id, pointName: point1.name, lessonId: lesson1.id, lessonName: lesson1.name, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 5 },
      { pointId: point2.id, pointName: point2.name, lessonId: lesson2.id, lessonName: lesson2.name, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 5 },
    ];
    flow.pointCounts.value = { [point1.id]: 1, [point2.id]: 1 };
    flow.setPointCount(point1.id, 3);
    expect(flow.totalCount.value).toBe(4);
    expect(flow.pointCounts.value[point1.id]).toBe(3);
    vi.runAllTimers();
    await flush();
    expect(flow.loading.value).toBe(false);
  });

  it("抽题失败保留设置，题量不足时自动下调总数，统计中不能开始抽题", async () => {
    ctx.knowledge.list.mockResolvedValue({ items: catalog, permissions: { canManage: false } });
    ctx.api.assemblyScope.mockImplementation(async (body: { totalCount?: number | null }) => ({
      usableCount: 1, maxCount: 1,
      points: [{ pointId: point1.id, pointName: point1.name, lessonId: lesson1.id, lessonName: lesson1.name, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 1 }],
      allocation: body.totalCount ? [{ pointId: point1.id, count: 1 }] : null,
    }));
    const flow = scope.run(() => useAutoAssembly({ subject: () => "科学", gradeLevel: () => 5, paperId: () => "", excludeIds: () => [] }))!;
    await flow.openDrawer();
    flow.setPointIds([point1.id]);
    flow.setTotalCount(4);
    await flow.refreshScope();
    expect(flow.loading.value).toBe(false);
    expect(flow.wantedTotal.value).toBe(4);
    expect(flow.totalCount.value).toBe(1);
    expect(flow.clampHint.value).toContain("题目数量已调整为1");
    expect(flow.pointCounts.value[point1.id]).toBe(1);
    expect(flow.countSum.value).toBe(flow.totalCount.value);
    ctx.api.assemblyDraw.mockRejectedValue(new LiveApiError(422, "VALIDATION_ERROR", "invalid", undefined, [{ field: "pointCounts", code: "too_few", message: "所选范围目前最多可抽取1道题。" }]));
    await flow.startDraw();
    expect(flow.error.value).toContain("最多可抽取1道题");
    expect(flow.step.value).toBe("settings");
    const pending = deferred<any>();
    ctx.api.assemblyScope.mockImplementationOnce(() => pending.promise);
    const refreshing = flow.refreshScope();
    await flush();
    expect(flow.loading.value).toBe(true);
    expect(flow.hasDisplayedScope.value).toBe(true);
    expect(flow.scopePoints.value).toHaveLength(1);
    expect(flow.summaryLine.value).toContain("可用 1 道题");
    expect(flow.clampHint.value).toContain("题目数量已调整为1");
    expect(flow.drawBlockReason.value).toBe("");
    const drawing = flow.startDraw();
    expect(ctx.api.assemblyDraw).toHaveBeenCalledTimes(1);
    pending.resolve({
      usableCount: 1, maxCount: 1,
      points: [{ pointId: point1.id, pointName: point1.name, lessonId: lesson1.id, lessonName: lesson1.name, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 1 }],
      allocation: [{ pointId: point1.id, count: 1 }],
    });
    await refreshing;
    ctx.api.assemblyDraw.mockResolvedValueOnce({ items: [drawnItem(1, point1, lesson1, unit1, "来源题1")], total: 1 });
    await drawing;
    expect(flow.loading.value).toBe(false);
    expect(ctx.api.assemblyDraw).toHaveBeenCalledTimes(2);
  });

  it("重新统计期间保留已有课时和提示，取消勾选立即去掉该行", async () => {
    ctx.knowledge.list.mockResolvedValue({ items: catalog, permissions: { canManage: false } });
    ctx.api.assemblyScope.mockImplementation(async (body: { pointIds: string[]; totalCount?: number | null }) => ({
      usableCount: body.pointIds.length, maxCount: body.pointIds.length,
      points: body.pointIds.map((lessonId) => ({ pointId: lessonId, pointName: lessonId === point1.id ? lesson1.name : lesson2.name, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 1 })),
      allocation: body.totalCount ? body.pointIds.map((lessonId, index) => ({ pointId: lessonId, count: index === 0 ? Math.min(body.totalCount ?? 0, 1) : 0 })) : null,
    }));
    const flow = scope.run(() => useAutoAssembly({ subject: () => "科学", gradeLevel: () => 5, paperId: () => "", excludeIds: () => [] }))!;
    await flow.openDrawer();
    flow.setPointIds([point1.id, point2.id]);
    flow.setTotalCount(1);
    await flow.refreshScope();
    expect(flow.scopePoints.value.map((item) => item.pointId)).toEqual([point1.id, point2.id]);
    expect(flow.allocationHint.value).toContain("至少需要2道");
    const kept = flow.scopePoints.value[0];
    const pending = deferred<any>();
    ctx.api.assemblyScope.mockImplementationOnce(() => pending.promise);
    vi.useFakeTimers();
    flow.setTotalCount(1);
    expect(flow.loading.value).toBe(true);
    expect(flow.hasDisplayedScope.value).toBe(true);
    expect(flow.scopePoints.value[0]).toBe(kept);
    expect(flow.summaryLine.value).toContain("2 个知识点");
    expect(flow.allocationHint.value).toContain("至少需要2道");
    expect(flow.drawBlockReason.value).toBe("");
    vi.runAllTimers();
    await flush();
    pending.resolve({
      usableCount: 2, maxCount: 2,
      points: [
        { pointId: point1.id, pointName: point1.name, lessonId: lesson1.id, lessonName: lesson1.name, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 1 },
        { pointId: point2.id, pointName: lesson2.name, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 1 },
      ],
      allocation: null,
    });
    await flush();
    await flow.refreshScope();
    expect(flow.scopePoints.value).toHaveLength(2);
    const keptAfter = flow.scopePoints.value.find((item) => item.pointId === point1.id);
    const later = deferred<any>();
    ctx.api.assemblyScope.mockImplementation(() => later.promise);
    flow.setPointIds([point1.id]);
    expect(flow.scopePoints.value.map((item) => item.pointId)).toEqual([point1.id]);
    expect(flow.scopePoints.value[0]).toBe(keptAfter);
    expect(flow.hasDisplayedScope.value).toBe(true);
    later.resolve({
      usableCount: 1, maxCount: 1,
      points: [{ pointId: point1.id, pointName: point1.name, lessonId: lesson1.id, lessonName: lesson1.name, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 1 }],
      allocation: [{ pointId: point1.id, count: 1 }],
    });
    await flush();
    await flow.refreshScope();
    expect(flow.scopeReady.value).toBe(true);
    expect(flow.scopePoints.value.map((item) => item.pointId)).toEqual([point1.id]);
  });

  it("范围统计失败后不能沿用旧结果，重试成功后恢复", async () => {
    ctx.knowledge.list.mockResolvedValue({ items: catalog, permissions: { canManage: false } });
    ctx.api.assemblyScope.mockImplementation(async (body: { pointIds: string[]; totalCount?: number | null }) => ({
      usableCount: body.pointIds.length, maxCount: body.pointIds.length,
      points: body.pointIds.map((lessonId) => ({ pointId: lessonId, pointName: lessonId, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 2 })),
      allocation: body.totalCount ? body.pointIds.map((lessonId) => ({ pointId: lessonId, count: 1 })) : null,
    }));
    const flow = scope.run(() => useAutoAssembly({ subject: () => "科学", gradeLevel: () => 5, paperId: () => "", excludeIds: () => [] }))!;
    await flow.openDrawer();
    flow.setPointIds([point1.id]);
    await flow.refreshScope();
    expect(flow.scopeReady.value).toBe(true);
    expect(flow.usableCount.value).toBe(1);
    ctx.api.assemblyScope.mockRejectedValue(new LiveApiError(500, "INTERNAL_ERROR", "boom"));
    flow.setPointIds([point1.id, point2.id]);
    await flow.refreshScope();
    expect(flow.scopeFailed.value).toBe(true);
    expect(flow.scopeReady.value).toBe(false);
    expect(flow.error.value).toBe("可用题数没有统计成功，请重试。");
    expect(flow.scopePoints.value).toEqual([]);
    expect(flow.summaryLine.value).toBe("");
    expect(flow.pointIds.value).toEqual([point1.id, point2.id]);
    await flow.startDraw();
    expect(ctx.api.assemblyDraw).not.toHaveBeenCalled();
    ctx.api.assemblyScope.mockImplementation(async (body: { pointIds: string[]; totalCount?: number | null }) => ({
      usableCount: 4, maxCount: 4,
      points: body.pointIds.map((lessonId) => ({ pointId: lessonId, pointName: lessonId, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 2 })),
      allocation: body.totalCount ? body.pointIds.map((lessonId) => ({ pointId: lessonId, count: 1 })) : null,
    }));
    await flow.retryScope();
    expect(flow.scopeFailed.value).toBe(false);
    expect(flow.scopeReady.value).toBe(true);
    expect(flow.usableCount.value).toBe(4);
    expect(flow.scopePoints.value).toHaveLength(2);
  });

  it("修改题数后的统计失败同样不能抽题，清空总数不会改成1", async () => {
    ctx.knowledge.list.mockResolvedValue({ items: catalog, permissions: { canManage: false } });
    ctx.api.assemblyScope.mockImplementation(async (body: { totalCount?: number | null }) => ({
      usableCount: 3, maxCount: 3,
      points: [{ pointId: point1.id, pointName: point1.name, lessonId: lesson1.id, lessonName: lesson1.name, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 3 }],
      allocation: body.totalCount ? [{ pointId: point1.id, count: Math.min(body.totalCount, 3) }] : null,
    }));
    const flow = scope.run(() => useAutoAssembly({ subject: () => "科学", gradeLevel: () => 5, paperId: () => "", excludeIds: () => [] }))!;
    await flow.openDrawer();
    flow.setPointIds([point1.id]);
    await flow.refreshScope();
    vi.useFakeTimers();
    ctx.api.assemblyScope.mockRejectedValue(new LiveApiError(0, "NETWORK_ERROR", "无法连接服务。"));
    flow.setPointCount(point1.id, 2);
    expect(flow.totalCount.value).toBe(2);
    vi.runAllTimers();
    await flush();
    await flow.refreshScope(true);
    expect(flow.scopeFailed.value).toBe(true);
    expect(flow.drawBlockReason.value).toContain("请重试");
    await flow.startDraw();
    expect(ctx.api.assemblyDraw).not.toHaveBeenCalled();
    ctx.api.assemblyScope.mockImplementation(async (body: { totalCount?: number | null }) => ({
      usableCount: 3, maxCount: 3,
      points: [{ pointId: point1.id, pointName: point1.name, lessonId: lesson1.id, lessonName: lesson1.name, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 3 }],
      allocation: body.totalCount ? [{ pointId: point1.id, count: body.totalCount }] : null,
    }));
    await flow.retryScope();
    flow.setTotalCount(null);
    expect(flow.totalFixed.value).toBe(false);
    expect(flow.totalCount.value).toBe(2);
    expect(flow.pointCounts.value[point1.id]).toBe(2);
    expect(flow.countSum.value).toBe(2);
    flow.setPointCount(point1.id, 0);
    expect(flow.totalCount.value).toBe(0);
    expect(flow.countSum.value).toBe(0);
    vi.runAllTimers();
    await flush();
    await flow.refreshScope(true);
    expect(flow.drawBlockReason.value).toBe("请填写题目数量");
    await flow.startDraw();
    expect(flow.error.value).toBe("请填写题目数量");
  });

  it("可用题少于题目数量时下调总数，零可用题时说明原因", async () => {
    ctx.knowledge.list.mockResolvedValue({ items: catalog, permissions: { canManage: false } });
    ctx.api.assemblyScope.mockImplementation(async (body: { pointIds: string[]; totalCount?: number | null }) => ({
      usableCount: 3, maxCount: 3,
      points: body.pointIds.map((lessonId) => ({ pointId: lessonId, pointName: lessonId, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 1 })),
      allocation: body.totalCount ? body.pointIds.map((lessonId) => ({ pointId: lessonId, count: 1 })) : null,
    }));
    const flow = scope.run(() => useAutoAssembly({ subject: () => "科学", gradeLevel: () => 5, paperId: () => "", excludeIds: () => [] }))!;
    await flow.openDrawer();
    flow.setPointIds([point1.id, point2.id, point3.id]);
    await flow.refreshScope();
    expect(flow.totalFixed.value).toBe(false);
    expect(flow.totalCount.value).toBe(3);
    expect(flow.clampHint.value).toBe("");
    expect(flow.countSum.value).toBe(3);
    flow.setTotalCount(9);
    expect(flow.wantedTotal.value).toBe(9);
    expect(flow.totalCount.value).toBe(3);
    ctx.api.assemblyScope.mockImplementation(async (body: { pointIds: string[] }) => ({
      usableCount: 0, maxCount: 0,
      points: body.pointIds.map((lessonId) => ({ pointId: lessonId, pointName: lessonId, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 0 })),
      allocation: null,
    }));
    flow.setPointIds([point1.id]);
    await flow.refreshScope();
    expect(flow.drawBlockReason.value).toBe("所选范围暂无可用题。");
    await flow.startDraw();
    expect(ctx.api.assemblyDraw).not.toHaveBeenCalled();
  });

  it("范围变大后按教师原来的题目数量恢复，提示只在仍被上限限制时显示", async () => {
    ctx.knowledge.list.mockResolvedValue({ items: catalog, permissions: { canManage: false } });
    const extra = [uuid(31), uuid(32), uuid(33), uuid(34), uuid(35), uuid(36), uuid(37), uuid(38), uuid(39)];
    ctx.api.assemblyScope.mockImplementation(async (body: { pointIds: string[]; totalCount?: number | null }) => {
      const max = body.pointIds.length;
      const requested = body.totalCount ?? 0;
      const counts = body.pointIds.map(() => 0);
      for (let index = 0; index < Math.min(requested, max); index++) counts[index % Math.max(counts.length, 1)] += 1;
      return {
        usableCount: max, maxCount: max,
        points: body.pointIds.map((lessonId) => ({ pointId: lessonId, pointName: lessonId, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 1 })),
        allocation: body.totalCount ? body.pointIds.map((lessonId, index) => ({ pointId: lessonId, count: counts[index] ?? 0 })) : null,
      };
    });
    const flow = scope.run(() => useAutoAssembly({ subject: () => "科学", gradeLevel: () => 5, paperId: () => "", excludeIds: () => [] }))!;
    await flow.openDrawer();
    flow.setPointIds([point1.id]);
    await flow.refreshScope();
    expect(flow.totalFixed.value).toBe(false);
    expect(flow.totalCount.value).toBe(1);
    expect(flow.clampHint.value).toBe("");
    flow.setPointIds([point1.id, point2.id]);
    await flow.refreshScope();
    expect(flow.totalCount.value).toBe(2);
    flow.setPointIds([point1.id, point2.id, point3.id]);
    await flow.refreshScope();
    expect(flow.totalCount.value).toBe(3);
    expect(flow.countSum.value).toBe(3);
    flow.setTotalCount(10);
    await flow.refreshScope();
    expect(flow.totalFixed.value).toBe(true);
    expect(flow.wantedTotal.value).toBe(10);
    expect(flow.totalCount.value).toBe(3);
    expect(flow.clampHint.value).toBe("所选范围只有3道可用题，题目数量已调整为3。");
    flow.setPointIds([point1.id, point2.id, point3.id, ...extra]);
    await flow.refreshScope();
    expect(flow.wantedTotal.value).toBe(10);
    expect(flow.totalCount.value).toBe(10);
    expect(flow.clampHint.value).toBe("");
    flow.setPointIds([point1.id, point2.id, point3.id]);
    await flow.refreshScope();
    flow.setTotalCount(50);
    expect(flow.wantedTotal.value).toBe(50);
    expect(flow.totalCount.value).toBe(3);
    await flow.refreshScope();
    expect(flow.clampHint.value).toBe("所选范围只有3道可用题，题目数量已调整为3。");
    flow.setTotalCount(2);
    expect(flow.wantedTotal.value).toBe(2);
    expect(flow.totalCount.value).toBe(2);
    await flow.refreshScope();
    expect(flow.clampHint.value).toBe("");
    flow.setTotalCount(null);
    expect(flow.totalFixed.value).toBe(false);
    expect(flow.totalCount.value).toBe(2);
    flow.setPointIds([point1.id, point2.id]);
    await flow.refreshScope();
    expect(flow.totalFixed.value).toBe(false);
    expect(flow.totalCount.value).toBe(2);
    flow.close();
    expect(flow.totalCount.value).toBe(0);
    await flow.openDrawer();
    flow.setTotalCount(10);
    flow.setPointIds([point1.id]);
    await flow.refreshScope();
    expect(flow.totalCount.value).toBe(1);
    flow.close();
    await flow.openDrawer();
    expect(flow.totalFixed.value).toBe(false);
    expect(flow.totalCount.value).toBe(1);
    expect(flow.scopePoints.value).toHaveLength(1);
  });

  it("有锁定题时清空或低于锁定数量会说明原因，失败重试仍保留教师题数", async () => {
    ctx.knowledge.list.mockResolvedValue({ items: catalog, permissions: { canManage: false } });
    ctx.api.assemblyScope.mockImplementation(async (body: { totalCount?: number | null; pointCounts?: { pointId: string; count: number }[] }) => ({
      usableCount: 5, maxCount: 5,
      points: [{ pointId: point1.id, pointName: point1.name, lessonId: lesson1.id, lessonName: lesson1.name, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 5 }],
      allocation: body.pointCounts ?? (body.totalCount ? [{ pointId: point1.id, count: Math.min(body.totalCount, 5) }] : null),
    }));
    const drawn = [drawnItem(1, point1, lesson1, unit1, "来源题1"), drawnItem(2, point1, lesson1, unit1, "来源题2"), drawnItem(3, point1, lesson1, unit1, "来源题3")];
    ctx.api.assemblyDraw.mockResolvedValue({ items: drawn, total: 3 });
    const flow = scope.run(() => useAutoAssembly({ subject: () => "科学", gradeLevel: () => 5, paperId: () => "", excludeIds: () => [] }))!;
    await flow.openDrawer();
    flow.setPointIds([point1.id]);
    flow.setTotalCount(3);
    await flow.refreshScope();
    await flow.startDraw();
    flow.toggleLock(uuid(1));
    flow.toggleLock(uuid(2));
    flow.backToSettings();
    flow.setTotalCount(null);
    expect(flow.totalCount.value).toBe(2);
    expect(flow.wantedTotal.value).toBe(2);
    expect(flow.notice.value).toBe("已锁定2道题，题目数量不能少于2。");
    flow.setTotalCount(1);
    expect(flow.totalCount.value).toBe(2);
    expect(flow.notice.value).toBe("已锁定2道题，题目数量不能少于2。");
    expect(flow.clampHint.value).toBe("");
    flow.setTotalCount(4);
    expect(flow.wantedTotal.value).toBe(4);
    expect(flow.notice.value).toBe("");
    await flow.refreshScope();
    vi.useFakeTimers();
    flow.setPointCount(point1.id, 3);
    expect(flow.wantedTotal.value).toBe(3);
    ctx.api.assemblyScope.mockRejectedValue(new LiveApiError(500, "INTERNAL_ERROR", "boom"));
    vi.runAllTimers();
    await flush();
    await flow.refreshScope(true);
    expect(flow.scopeFailed.value).toBe(true);
    ctx.api.assemblyScope.mockImplementation(async (body: { totalCount?: number | null; pointCounts?: { pointId: string; count: number }[] }) => ({
      usableCount: 5, maxCount: 5,
      points: [{ pointId: point1.id, pointName: point1.name, lessonId: lesson1.id, lessonName: lesson1.name, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 5 }],
      allocation: body.pointCounts ?? (body.totalCount ? [{ pointId: point1.id, count: body.totalCount }] : null),
    }));
    await flow.retryScope();
    expect(flow.pointCounts.value[point1.id]).toBe(3);
    expect(flow.totalCount.value).toBe(3);
    expect(flow.wantedTotal.value).toBe(3);
  });

  it("更换没有其他可用题时说明原因并保持原题", async () => {
    ctx.knowledge.list.mockResolvedValue({ items: catalog, permissions: { canManage: false } });
    ctx.api.assemblyScope.mockImplementation(async (body: { totalCount?: number | null }) => ({
      usableCount: 1, maxCount: 1,
      points: [{ pointId: point2.id, pointName: "第6课制作“月球小车”", unitId: unit1.id, unitName: "运动和力", bookId: book.id, bookName: book.name, usableCount: 1 }],
      allocation: body.totalCount ? [{ pointId: point2.id, count: 1 }] : null,
    }));
    const only = { ...drawnItem(6, point2, lesson2, unit1, "月球小车"), pointName: "第6课制作“月球小车”" };
    ctx.api.assemblyDraw.mockResolvedValueOnce({ items: [only], total: 1 });
    const flow = scope.run(() => useAutoAssembly({ subject: () => "科学", gradeLevel: () => 5, paperId: () => "", excludeIds: () => [] }))!;
    await flow.openDrawer();
    flow.setPointIds([point2.id]);
    flow.setTotalCount(1);
    await flow.refreshScope();
    await flow.startDraw();
    const before = flow.drawn.value.map((item) => item.questionId);
    ctx.api.assemblyDraw.mockRejectedValueOnce(new LiveApiError(422, "VALIDATION_ERROR", "invalid", undefined, [{ field: "replaceQuestionId", code: "no_alternative", message: "这道题暂时没有别的题目可以替换。" }]));
    await flow.swap(flow.drawn.value[0]!);
    expect(flow.error.value).toBe("第6课制作“月球小车”没有其他可用题了，这道题保持不变。");
    expect(flow.drawn.value.map((item) => item.questionId)).toEqual(before);
    ctx.api.assemblyDraw.mockResolvedValueOnce({ items: [only], total: 1 });
    await flow.swap(flow.drawn.value[0]!);
    expect(flow.error.value).toBe("第6课制作“月球小车”没有其他可用题了，这道题保持不变。");
    expect(flow.drawn.value.map((item) => item.questionId)).toEqual(before);
  });

  it("关闭再打开会重新统计并恢复课时行，未完成时关闭也不会卡住", async () => {
    ctx.knowledge.list.mockResolvedValue({ items: catalog, permissions: { canManage: false } });
    ctx.api.assemblyScope.mockImplementation(async (body: { pointIds: string[]; totalCount?: number | null }) => ({
      usableCount: body.pointIds.length, maxCount: body.pointIds.length,
      points: body.pointIds.map((lessonId) => ({ pointId: lessonId, pointName: lessonId, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 1 })),
      allocation: body.totalCount ? body.pointIds.map((lessonId) => ({ pointId: lessonId, count: 1 })) : null,
    }));
    const flow = scope.run(() => useAutoAssembly({ subject: () => "科学", gradeLevel: () => 5, paperId: () => "", excludeIds: () => [] }))!;
    await flow.openDrawer();
    flow.setPointIds([point1.id]);
    await flow.refreshScope();
    expect(flow.scopePoints.value).toHaveLength(1);
    expect(flow.totalCount.value).toBe(1);
    const calls = ctx.api.assemblyScope.mock.calls.length;
    flow.close();
    expect(flow.loading.value).toBe(false);
    await flow.openDrawer();
    expect(ctx.api.assemblyScope.mock.calls.length).toBeGreaterThan(calls);
    expect(flow.scopeReady.value).toBe(true);
    expect(flow.scopePoints.value.map((item) => item.pointId)).toEqual([point1.id]);
    expect(flow.totalFixed.value).toBe(false);
    expect(flow.totalCount.value).toBe(1);
    expect(flow.loading.value).toBe(false);

    const pending = deferred<any>();
    ctx.api.assemblyScope.mockImplementationOnce(() => pending.promise);
    flow.close();
    const reopening = flow.openDrawer();
    await flush();
    expect(flow.loading.value).toBe(true);
    flow.close();
    pending.resolve({
      usableCount: 9, maxCount: 9,
      points: [{ pointId: point1.id, pointName: point1.name, lessonId: lesson1.id, lessonName: lesson1.name, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 9 }],
      allocation: null,
    });
    await reopening;
    await flush();
    expect(flow.open.value).toBe(false);
    expect(flow.scopePoints.value).toEqual([]);
    ctx.api.assemblyScope.mockImplementation(async (body: { pointIds: string[]; totalCount?: number | null }) => ({
      usableCount: 2, maxCount: 2,
      points: body.pointIds.map((lessonId) => ({ pointId: lessonId, pointName: lessonId, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 2 })),
      allocation: body.totalCount ? body.pointIds.map((lessonId) => ({ pointId: lessonId, count: 1 })) : null,
    }));
    await flow.openDrawer();
    expect(flow.loading.value).toBe(false);
    expect(flow.scopeReady.value).toBe(true);
    expect(flow.scopePoints.value).toHaveLength(1);
    expect(flow.usableCount.value).toBe(2);
  });

  it("重新打开后统计失败可以重试，取消全部勾选后题数回到想要的数量", async () => {
    ctx.knowledge.list.mockResolvedValue({ items: catalog, permissions: { canManage: false } });
    ctx.api.assemblyScope.mockImplementation(async (body: { pointIds: string[]; totalCount?: number | null }) => ({
      usableCount: 1, maxCount: 1,
      points: body.pointIds.map((lessonId) => ({ pointId: lessonId, pointName: lessonId, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 1 })),
      allocation: body.totalCount ? [{ pointId: point1.id, count: 1 }] : null,
    }));
    const flow = scope.run(() => useAutoAssembly({ subject: () => "科学", gradeLevel: () => 5, paperId: () => "", excludeIds: () => [] }))!;
    await flow.openDrawer();
    flow.setPointIds([point1.id]);
    await flow.refreshScope();
    expect(flow.totalCount.value).toBe(1);
    flow.close();
    ctx.api.assemblyScope.mockRejectedValue(new LiveApiError(500, "INTERNAL_ERROR", "boom"));
    await flow.openDrawer();
    expect(flow.scopeFailed.value).toBe(true);
    expect(flow.error.value).toBe("可用题数没有统计成功，请重试。");
    expect(flow.pointIds.value).toEqual([point1.id]);
    expect(flow.loading.value).toBe(false);
    ctx.api.assemblyScope.mockImplementation(async (body: { pointIds: string[]; totalCount?: number | null }) => ({
      usableCount: 1, maxCount: 1,
      points: body.pointIds.map((lessonId) => ({ pointId: lessonId, pointName: lessonId, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 1 })),
      allocation: body.totalCount ? [{ pointId: point1.id, count: 1 }] : null,
    }));
    await flow.retryScope();
    expect(flow.scopeReady.value).toBe(true);
    expect(flow.scopePoints.value).toHaveLength(1);
    flow.setPointIds([]);
    await flush();
    expect(flow.selectedPointIds.value).toEqual([]);
    expect(flow.totalFixed.value).toBe(false);
    expect(flow.totalCount.value).toBe(0);
    expect(flow.loading.value).toBe(false);
    expect(flow.drawBlockReason.value).toBe("请先勾选出题范围。");
    flow.close();
    await flow.openDrawer();
    expect(flow.pointIds.value).toEqual(defaultAssemblyPointIds(catalog, "科学", 5));
    expect(flow.loading.value).toBe(false);
    expect(flow.selectedPointIds.value.length).toBeGreaterThan(0);
    flow.setTotalCount(null);
    flow.setPointIds([point1.id]);
    await flow.refreshScope();
    flow.setPointIds([]);
    expect(flow.totalFixed.value).toBe(false);
    expect(flow.totalCount.value).toBe(0);
  });

  it("五年级试卷只显示本年级册书，全部搜索带年级，六年级阅读位置不会打开", async () => {
    vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => { callback(0); return 1; });
    const book6 = node({ id: uuid(40), nodeType: "book", name: "六年级科学上册", subject: "科学", gradeLevel: 6, sortOrder: 2 });
    const unit6 = node({ id: uuid(41), nodeType: "unit", name: "六年级单元", parentId: book6.id, sortOrder: 1 });
    const lesson6 = node({ id: uuid(42), nodeType: "lesson", name: "六年级课", parentId: unit6.id, sortOrder: 1 });
    const point6 = node({ id: uuid(43), nodeType: "point", name: "六年级点", parentId: lesson6.id, sortOrder: 1 });
    const items = [...catalog, book6, unit6, lesson6, point6];
    ctx.knowledge.list.mockResolvedValue({ items, permissions: { canManage: false } });
    ctx.questions.catalog.mockResolvedValue({ pointIds: [point1.id, point6.id] });
    ctx.questions.list.mockResolvedValue({ items: [], page: 1, pageSize: 20, total: 0 });
    const stored = new Map<string, string>([["qingjuan:question-bank:teacher:teacher", JSON.stringify({ bookId: book6.id, nodeId: book6.id, offset: 0 })]]);
    const storage = { getItem: (key: string) => stored.get(key) ?? null, setItem: (key: string, value: string) => { stored.set(key, value); } };
    vi.stubGlobal("sessionStorage", storage);
    vi.stubGlobal("localStorage", storage);
    const grade = reactive({ value: 5 as number | null });
    const browser = scope.run(() => useQuestionBankBrowser("科学", { gradeLevel: () => grade.value, exceptPaperId: () => "" }))!;
    await flush();
    await browser.loadCatalog();
    await flush();
    expect(browser.books.value.map((item) => item.name)).toEqual(["五年级科学上册"]);
    expect(browser.position.value?.bookId).toBe(book.id);
    browser.scope.value = "all";
    browser.keyword.value = "六年级";
    await browser.submit();
    await flush();
    expect(ctx.questions.list.mock.calls.at(-1)?.[0]).toEqual(expect.objectContaining({ gradeLevel: 5, keyword: "六年级" }));
    expect(browser.questionPaths({ knowledgePointIds: [point1.id, point6.id] } as never).map((item) => item.bookId)).toEqual([book.id]);
    browser.openResult(book6.id, point6.id, uuid(9));
    expect(browser.position.value?.bookId).toBe(book.id);

    const plain = scope.run(() => useQuestionBankBrowser("科学", { gradeLevel: () => null, exceptPaperId: () => "" }))!;
    await flush();
    await plain.loadCatalog();
    await flush();
    expect(plain.books.value.map((item) => item.name)).toEqual(["五年级科学上册", "六年级科学上册"]);

    grade.value = 4;
    await flush();
    expect(browser.books.value).toEqual([]);
    expect(browser.gradeEmptyText.value).toBe("题库里还没有四年级的册书");
    expect(browser.catalogLoading.value).toBe(false);

    const bank = scope.run(() => useQuestionBankBrowser())!;
    await flush();
    await bank.loadCatalog();
    await flush();
    expect(bank.books.value.map((item) => item.name)).toEqual(["五年级科学上册", "六年级科学上册"]);
    expect(bank.position.value?.bookId).toBe(book6.id);
  });

  it("改年级后去掉其他年级课时，并作废含这些课时的预览", async () => {
    const book6 = node({ id: uuid(40), nodeType: "book", name: "六年级科学上册", subject: "科学", gradeLevel: 6, sortOrder: 2 });
    const unit6 = node({ id: uuid(41), nodeType: "unit", name: "六年级单元", parentId: book6.id, sortOrder: 1 });
    const lesson6 = node({ id: uuid(42), nodeType: "lesson", name: "六年级课", parentId: unit6.id, sortOrder: 1 });
    const point6 = node({ id: uuid(43), nodeType: "point", name: "六年级点", parentId: lesson6.id, sortOrder: 1 });
    ctx.knowledge.list.mockResolvedValue({ items: [...catalog, book6, unit6, lesson6, point6], permissions: { canManage: false } });
    ctx.api.assemblyScope.mockImplementation(async (body: { pointIds: string[]; totalCount?: number | null }) => ({
      usableCount: body.pointIds.length, maxCount: body.pointIds.length,
      points: body.pointIds.map((lessonId) => ({ pointId: lessonId, pointName: lessonId, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 1 })),
      allocation: body.totalCount ? body.pointIds.map((lessonId) => ({ pointId: lessonId, count: 1 })) : null,
    }));
    ctx.api.assemblyDraw.mockResolvedValue({ items: [drawnItem(1, point1, lesson1, unit1, "五年级题"), drawnItem(2, point6, lesson6, unit6, "六年级题")], total: 2 });
    const grade = reactive({ value: null as number | null });
    const flow = scope.run(() => useAutoAssembly({ subject: () => "科学", gradeLevel: () => grade.value, paperId: () => "", excludeIds: () => [] }))!;
    await flow.openDrawer();
    expect(flow.books.value.map((item) => item.name)).toEqual(["五年级科学上册", "六年级科学上册"]);
    flow.setPointIds([point1.id, point6.id]);
    flow.setTotalCount(2);
    await flow.refreshScope();
    await flow.startDraw();
    expect(flow.drawn.value).toHaveLength(2);
    grade.value = 5;
    await flush();
    expect(flow.books.value.map((item) => item.name)).toEqual(["五年级科学上册"]);
    expect(flow.pointIds.value).toEqual([point1.id]);
    expect(flow.drawn.value).toEqual([]);
    expect(flow.step.value).toBe("settings");
    expect(ctx.api.assemblyScope.mock.calls.at(-1)?.[0]).toEqual(expect.objectContaining({ gradeLevel: 5, pointIds: [point1.id] }));
  });

  it("改试卷年级后取消尚未加入的其他年级勾选", async () => {
    ctx.historyState.qingjuanNewPaper = { title: "科学练习", subject: "科学", description: "", gradeLevel: null };
    ctx.historyState.qingjuanNewPaperOwner = ctx.session.principalKey;
    const editor = scope.run(usePaperEditor)!;
    const book6 = node({ id: uuid(40), nodeType: "book", name: "六年级科学上册", subject: "科学", gradeLevel: 6 });
    ctx.knowledge.list.mockResolvedValue({ items: [...catalog, book6], permissions: { canManage: false } });
    const fifth = { id: uuid(1), subject: "科学", status: "active", stemPreview: "五年级题", knowledgeGroups: { books: [book], units: [], lessons: [], points: [] } };
    const sixth = { id: uuid(2), subject: "科学", status: "active", stemPreview: "六年级题", knowledgeGroups: { books: [book6], units: [], lessons: [], points: [] } };
    editor.togglePicker(fifth as never, true);
    editor.togglePicker(sixth as never, true);
    expect(editor.pickerSelected.value.map((row) => row.id)).toEqual([uuid(1), uuid(2)]);
    expect(await editor.applyPaperInfo({ title: "科学练习", subject: "科学", description: "", gradeLevel: 5 })).toBe(true);
    expect(editor.pickerSelected.value.map((row) => row.id)).toEqual([uuid(1)]);
  });

  it("取消一课的知识点后会按剩下的范围重新分配题数", async () => {
    ctx.knowledge.list.mockResolvedValue({ items: catalog, permissions: { canManage: false } });
    ctx.api.assemblyScope.mockImplementation(async (body: { pointIds: string[]; totalCount?: number | null }) => ({
      usableCount: body.pointIds.length * 2,
      maxCount: body.pointIds.length * 2,
      points: body.pointIds.map((pointId) => ({
        pointId,
        pointName: pointId === point1.id ? point1.name : point2.name,
        lessonId: pointId === point1.id ? lesson1.id : lesson2.id,
        lessonName: pointId === point1.id ? lesson1.name : lesson2.name,
        unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 2,
      })),
      allocation: body.totalCount ? body.pointIds.map((pointId, index) => ({ pointId, count: index === 0 ? body.totalCount : 0 })) : null,
    }));
    const flow = scope.run(() => useAutoAssembly({ subject: () => "科学", gradeLevel: () => 5, paperId: () => "", excludeIds: () => [] }))!;
    await flow.openDrawer();
    flow.setPointIds([point1.id, point2.id]);
    flow.setTotalCount(2);
    await flow.refreshScope();
    expect(flow.pointCounts.value[point1.id]).toBe(2);
    flow.setPointIds([point2.id]);
    await flow.refreshScope();
    expect(flow.pointIds.value).toEqual([point2.id]);
    expect(flow.scopePoints.value.map((item) => item.pointId)).toEqual([point2.id]);
    expect(flow.pointCounts.value[point2.id]).toBe(2);
    expect(flow.pointCounts.value[point1.id]).toBeUndefined();
    expect(flow.totalCount.value).toBe(2);
  });

  it("超过100个知识点仍会提交范围，手动改题数同步总数，锁定题限制下限", async () => {
    const extraPoints = Array.from({ length: 120 }, (_, index) => node({ id: uuid(200 + index), nodeType: "point", name: `扩容点${index + 1}`, parentId: lesson1.id, sortOrder: index + 2 }));
    ctx.knowledge.list.mockResolvedValue({ items: [...catalog, ...extraPoints], permissions: { canManage: false } });
    ctx.api.assemblyScope.mockImplementation(async (body: { pointIds: string[]; totalCount?: number | null; pointCounts?: { pointId: string; count: number }[] }) => ({
      usableCount: body.pointIds.length, maxCount: body.pointIds.length,
      points: body.pointIds.map((pointId) => ({ pointId, pointName: pointId, lessonId: lesson1.id, lessonName: lesson1.name, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 2 })),
      allocation: body.pointCounts ?? (body.totalCount ? body.pointIds.map((pointId, index) => ({ pointId, count: index === 0 ? Math.min(body.totalCount ?? 0, 2) : 0 })) : null),
    }));
    const flow = scope.run(() => useAutoAssembly({ subject: () => "科学", gradeLevel: () => 5, paperId: () => "", excludeIds: () => [] }))!;
    await flow.openDrawer();
    const ids = [point1.id, point2.id, point3.id, ...extraPoints.map((item) => item.id)];
    expect(ids.length).toBeGreaterThan(100);
    flow.setPointIds(ids);
    await flow.refreshScope();
    expect(ctx.api.assemblyScope.mock.calls.at(-1)?.[0].pointIds).toHaveLength(ids.length);
    expect(flow.scopePoints.value).toHaveLength(ids.length);
    flow.setPointCount(point1.id, 2);
    expect(flow.totalCount.value).toBe(ids.length + 1);
    expect(flow.pointCounts.value[point1.id]).toBe(2);
    expect(flow.isPointFixed(point1.id)).toBe(true);
    flow.setTotalCount(2);
    await flow.refreshScope();
    const drawn = [drawnItem(1, point1, lesson1, unit1, "来源题1"), drawnItem(2, point1, lesson1, unit1, "来源题2")];
    ctx.api.assemblyDraw.mockResolvedValue({ items: drawn, total: 2 });
    await flow.startDraw();
    flow.toggleLock(uuid(1));
    flow.backToSettings();
    flow.setPointCount(point1.id, 0);
    expect(flow.pointCounts.value[point1.id]).toBe(1);
  });

  it("随机组卷逐个加题不会重分其他知识点，总数保持自动合计", async () => {
    const point4 = node({ id: uuid(26), nodeType: "point", name: "第四点", parentId: lesson1.id, sortOrder: 3 });
    const items = [...catalog, point4];
    ctx.knowledge.list.mockResolvedValue({ items, permissions: { canManage: false } });
    const points = [point1, point2, point3, point4];
    ctx.api.assemblyScope.mockImplementation(async (body: { pointIds: string[]; totalCount?: number | null }) => ({
      usableCount: body.pointIds.length * 4, maxCount: body.pointIds.length * 4,
      points: body.pointIds.map((pointId) => ({ pointId, pointName: pointId, lessonId: lesson1.id, lessonName: lesson1.name, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 4 })),
      allocation: body.totalCount ? body.pointIds.map((pointId) => ({ pointId, count: 1 })) : null,
    }));
    const flow = scope.run(() => useAutoAssembly({ subject: () => "科学", gradeLevel: () => 5, paperId: () => "", excludeIds: () => [] }))!;
    await flow.openDrawer();
    flow.setPointIds([]);
    await flush();
    expect(flow.totalCount.value).toBe(0);
    expect(flow.totalFixed.value).toBe(false);
    for (const point of points) {
      flow.setPointCount(point.id, 1);
      flow.setPointCount(point.id, 2);
    }
    await flow.refreshScope(true);
    expect(points.map((point) => flow.pointCounts.value[point.id])).toEqual([2, 2, 2, 2]);
    expect(flow.totalCount.value).toBe(8);
    expect(flow.totalFixed.value).toBe(false);
    expect(flow.totalModeLabel.value).toBe("自动合计");
  });

  it("总数已定时按可用题分配，改范围后仍保持总数", async () => {
    ctx.knowledge.list.mockResolvedValue({ items: catalog, permissions: { canManage: false } });
    ctx.api.assemblyScope.mockImplementation(async (body: { pointIds: string[]; totalCount?: number | null }) => {
      const usable = Object.fromEntries(body.pointIds.map((pointId, index) => [pointId, index === 0 ? 6 : 2]));
      const total = body.totalCount ?? 0;
      const allocation = body.pointIds.map((pointId) => ({ pointId, count: 0 }));
      let left = total;
      for (const row of allocation) {
        if (left <= 0) break;
        row.count = 1;
        left -= 1;
      }
      for (const row of allocation) {
        const extra = Math.min(left, (usable[row.pointId] ?? 0) - row.count);
        row.count += extra;
        left -= extra;
      }
      return {
        usableCount: body.pointIds.reduce((sum, pointId) => sum + (usable[pointId] ?? 0), 0),
        maxCount: body.pointIds.reduce((sum, pointId) => sum + (usable[pointId] ?? 0), 0),
        points: body.pointIds.map((pointId) => ({ pointId, pointName: pointId, lessonId: lesson1.id, lessonName: lesson1.name, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: usable[pointId] ?? 0 })),
        allocation: body.totalCount ? allocation : null,
      };
    });
    const flow = scope.run(() => useAutoAssembly({ subject: () => "科学", gradeLevel: () => 5, paperId: () => "", excludeIds: () => [] }))!;
    await flow.openDrawer();
    flow.setPointIds([point1.id, point2.id]);
    await flow.refreshScope();
    flow.setTotalCount(5);
    await flow.refreshScope();
    expect(flow.totalFixed.value).toBe(true);
    expect(flow.totalCount.value).toBe(5);
    expect(flow.pointCounts.value[point1.id]).toBeGreaterThan(flow.pointCounts.value[point2.id] ?? 0);
    expect(flow.countSum.value).toBe(5);
    flow.setPointIds([point1.id, point2.id, point3.id]);
    await flow.refreshScope();
    expect(flow.totalCount.value).toBe(5);
    expect(flow.countSum.value).toBe(5);
    flow.setTotalCount(1);
    await flow.refreshScope();
    expect(flow.allocationHint.value).toContain("至少需要3道");
  });

  it("总数已定后改一个知识点只做最小调整，改总数也只动自动知识点", async () => {
    const extras = [uuid(61), uuid(62), uuid(63)];
    ctx.knowledge.list.mockResolvedValue({ items: catalog, permissions: { canManage: false } });
    const ids = [point1.id, point2.id, point3.id, ...extras];
    const usable = { [point1.id]: 20, [point2.id]: 20, [point3.id]: 20, [extras[0]!]: 20, [extras[1]!]: 20, [extras[2]!]: 20 };
    ctx.api.assemblyScope.mockImplementation(async (body: { pointIds: string[]; totalCount?: number | null }) => {
      const allocation = body.pointIds.map((pointId) => ({ pointId, count: 0 }));
      let left = body.totalCount ?? 0;
      for (const row of allocation) {
        if (left <= 0) break;
        row.count = 1;
        left -= 1;
      }
      let index = 0;
      while (left > 0 && allocation.length) {
        const row = allocation[index % allocation.length]!;
        if (row.count < (usable[row.pointId as keyof typeof usable] ?? 20)) {
          row.count += 1;
          left -= 1;
        }
        index += 1;
        if (index > 400) break;
      }
      return {
        usableCount: body.pointIds.length * 20, maxCount: body.pointIds.length * 20,
        points: body.pointIds.map((pointId) => ({ pointId, pointName: pointId, lessonId: lesson1.id, lessonName: lesson1.name, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 20 })),
        allocation: body.totalCount ? allocation : null,
      };
    });
    const flow = scope.run(() => useAutoAssembly({ subject: () => "科学", gradeLevel: () => 5, paperId: () => "", excludeIds: () => [] }))!;
    await flow.openDrawer();
    flow.setPointIds(ids);
    await flow.refreshScope();
    flow.setTotalCount(50);
    await flow.refreshScope();
    expect(flow.pointCounts.value[point1.id]).toBeGreaterThanOrEqual(2);
    const target = point1.id;
    flow.setPointCount(target, 2);
    expect(flow.pointCounts.value[target]).toBe(2);
    expect(flow.totalCount.value).toBe(50);
    const beforeIncrease = { ...flow.pointCounts.value };
    flow.setPointCount(target, 5);
    expect(flow.isPointFixed(target)).toBe(true);
    expect(flow.pointCounts.value[target]).toBe(5);
    expect(flow.totalCount.value).toBe(50);
    expect(flow.countSum.value).toBe(50);
    const expected = takeFromLargestAuto(beforeIncrease, ids.filter((id) => id !== target), 3, () => 0);
    for (const id of ids.filter((item) => item !== target)) {
      expect(flow.pointCounts.value[id]).toBe(expected.counts[id]);
    }
    const afterIncrease = { ...flow.pointCounts.value };
    flow.setTotalCount(60);
    expect(flow.pointCounts.value[target]).toBe(5);
    expect(flow.totalCount.value).toBe(60);
    expect(flow.countSum.value).toBe(60);
    for (const id of ids.filter((item) => item !== target)) {
      expect(flow.pointCounts.value[id]).toBeGreaterThanOrEqual(afterIncrease[id] ?? 0);
    }
    flow.setTotalCount(50);
    expect(flow.pointCounts.value[target]).toBe(5);
    expect(flow.totalCount.value).toBe(50);
    expect(flow.countSum.value).toBe(50);
    flow.releasePointFixed(target);
    expect(flow.isPointFixed(target)).toBe(false);
    flow.setPointCount(point2.id, 4);
    flow.redistributeAll();
    await flow.refreshScope();
    expect(flow.fixedPointIds.value).toEqual([]);
    expect(flow.totalCount.value).toBe(50);
    flow.setPointCount(point3.id, 3);
    flow.setPointIds(ids.filter((id) => id !== point3.id));
    expect(flow.isPointFixed(point3.id)).toBe(false);
  });

  it("自动知识点顶满时抬高总数，超过上限时停在最大并提示", async () => {
    ctx.knowledge.list.mockResolvedValue({ items: catalog, permissions: { canManage: false } });
    ctx.api.assemblyScope.mockImplementation(async (body: { pointIds: string[]; totalCount?: number | null }) => ({
      usableCount: body.pointIds.length * 3, maxCount: body.pointIds.length * 3,
      points: body.pointIds.map((pointId) => ({ pointId, pointName: pointId, lessonId: lesson1.id, lessonName: lesson1.name, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 3 })),
      allocation: body.totalCount ? body.pointIds.map((pointId, index) => ({ pointId, count: index === 0 ? Math.min(3, body.totalCount ?? 0) : Math.max(0, Math.min(3, (body.totalCount ?? 0) - 3)) })) : null,
    }));
    const flow = scope.run(() => useAutoAssembly({ subject: () => "科学", gradeLevel: () => 5, paperId: () => "", excludeIds: () => [] }))!;
    await flow.openDrawer();
    flow.setPointIds([point1.id, point2.id]);
    await flow.refreshScope();
    flow.setTotalCount(4);
    await flow.refreshScope();
    flow.setPointCount(point1.id, 3);
    flow.setPointCount(point2.id, 3);
    expect(flow.totalCount.value).toBe(6);
    expect(flow.notice.value).toBe(stickyTotalRaisedNotice(6));
    flow.setTotalCount(20);
    expect(flow.totalCount.value).toBe(6);
    expect(flow.notice.value).toBe(stickyTotalRaisedNotice(6));
    flow.setTotalCount(2);
    expect(flow.totalCount.value).toBe(6);
    expect(flow.notice.value).toBe(stickyTotalRaisedNotice(6));
    flow.redistributeAll();
    expect(flow.notice.value).toBe("");
  });

  it("过期自动分配不会覆盖手动题数，加载中的知识点连按两次加号得到2", async () => {
    ctx.knowledge.list.mockResolvedValue({ items: catalog, permissions: { canManage: false } });
    ctx.api.assemblyScope.mockImplementation(async (body: { pointIds: string[]; totalCount?: number | null }) => ({
      usableCount: body.pointIds.length * 5, maxCount: body.pointIds.length * 5,
      points: body.pointIds.map((pointId) => ({ pointId, pointName: pointId, lessonId: lesson1.id, lessonName: lesson1.name, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 5 })),
      allocation: body.totalCount ? body.pointIds.map((pointId) => ({ pointId, count: 1 })) : null,
    }));
    const flow = scope.run(() => useAutoAssembly({ subject: () => "科学", gradeLevel: () => 5, paperId: () => "", excludeIds: () => [] }))!;
    await flow.openDrawer();
    flow.setPointIds([point1.id, point2.id]);
    await flow.refreshScope();
    flow.setTotalCount(6);
    const stale = deferred<any>();
    ctx.api.assemblyScope.mockImplementationOnce(() => stale.promise);
    const pending = flow.refreshScope();
    await flush();
    flow.setPointCount(point1.id, 4);
    expect(flow.pointCounts.value[point1.id]).toBe(4);
    stale.resolve({
      usableCount: 10, maxCount: 10,
      points: [
        { pointId: point1.id, pointName: point1.name, lessonId: lesson1.id, lessonName: lesson1.name, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 5 },
        { pointId: point2.id, pointName: point2.name, lessonId: lesson2.id, lessonName: lesson2.name, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 5 },
      ],
      allocation: [{ pointId: point1.id, count: 1 }, { pointId: point2.id, count: 5 }],
    });
    await pending;
    await flush();
    expect(flow.pointCounts.value[point1.id]).toBe(4);
    expect(flow.isPointFixed(point1.id)).toBe(true);

    flow.setPointIds([]);
    await flush();
    const loading = deferred<any>();
    ctx.api.assemblyScope.mockImplementation(() => loading.promise);
    flow.setPointCount(point3.id, 1);
    flow.setPointCount(point3.id, 2);
    expect(flow.pointCounts.value[point3.id]).toBe(2);
    loading.resolve({
      usableCount: 5, maxCount: 5,
      points: [{ pointId: point3.id, pointName: point3.name, lessonId: lesson3.id, lessonName: lesson3.name, unitId: unit2.id, unitName: unit2.name, bookId: book.id, bookName: book.name, usableCount: 5 }],
      allocation: null,
    });
    await flow.refreshScope(true);
    expect(flow.pointCounts.value[point3.id]).toBe(2);
    expect(flow.totalCount.value).toBe(2);
  });

  it("锁定题仍是知识点下限，取消勾选会去掉已定", async () => {
    ctx.knowledge.list.mockResolvedValue({ items: catalog, permissions: { canManage: false } });
    ctx.api.assemblyScope.mockImplementation(async (body: { pointIds: string[]; totalCount?: number | null }) => ({
      usableCount: body.pointIds.length * 4, maxCount: body.pointIds.length * 4,
      points: body.pointIds.map((pointId) => ({ pointId, pointName: pointId, lessonId: lesson1.id, lessonName: lesson1.name, unitId: unit1.id, unitName: unit1.name, bookId: book.id, bookName: book.name, usableCount: 4 })),
      allocation: body.totalCount ? body.pointIds.map((pointId) => ({ pointId, count: Math.min(2, body.totalCount ?? 0) })) : null,
    }));
    const drawn = [drawnItem(1, point1, lesson1, unit1, "来源题1"), drawnItem(2, point1, lesson1, unit1, "来源题2")];
    ctx.api.assemblyDraw.mockResolvedValue({ items: drawn, total: 2 });
    const flow = scope.run(() => useAutoAssembly({ subject: () => "科学", gradeLevel: () => 5, paperId: () => "", excludeIds: () => [] }))!;
    await flow.openDrawer();
    flow.setPointIds([point1.id]);
    flow.setTotalCount(2);
    await flow.refreshScope();
    await flow.startDraw();
    flow.toggleLock(uuid(1));
    flow.toggleLock(uuid(2));
    flow.backToSettings();
    flow.setPointCount(point1.id, 0);
    expect(flow.pointCounts.value[point1.id]).toBe(2);
    flow.setPointCount(point1.id, 3);
    expect(flow.isPointFixed(point1.id)).toBe(true);
    flow.setPointIds([]);
    expect(flow.isPointFixed(point1.id)).toBe(false);
  });
});

describe("随机组卷最小调整", () => {
  it("从最大自动知识点轮流减一，并优先补给可用更多且已分更少的知识点", () => {
    const taken = takeFromLargestAuto({ a: 4, b: 4, c: 2 }, ["a", "b", "c"], 3, () => 0);
    expect(taken.counts).toEqual({ a: 2, b: 3, c: 2 });
    expect(taken.taken).toBe(3);
    const given = giveToAutoPreferUsable({ a: 1, b: 1 }, ["a", "b"], 2, (id) => id === "a" ? 5 : 3);
    expect(given.counts.a).toBe(3);
    expect(given.counts.b).toBe(1);
  });
});
