import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { effectScope, nextTick, reactive, type EffectScope } from "vue";
import { readFileSync } from "node:fs";
import { LiveApiError } from "../src/live/http";
import { newQuestion } from "../src/live/questions/model";
import { itemFromQuestion, serializePaper } from "../src/live/papers/model";
import { paperKnowledgeCounts, paperStepState } from "../src/live/papers/counts";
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

const uuid = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const time = "2026-11-10T10:00:00.123456Z";
const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf8");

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
    books: [node({ id: uuid(10), nodeType: "book", name: "五年级科学上册", gradeLevel: 5, subject: "科学" })],
    units: [node({ id: uuid(11), nodeType: "unit", name: "第一单元", parentId: uuid(10) })],
    lessons: [node({ id: uuid(n === 2 ? 14 : 12), nodeType: "lesson", name: n === 2 ? "第二课" : "第一课", parentId: uuid(11) })],
    points: [node({ id: uuid(900), nodeType: "point", name: "观察", parentId: uuid(12) })],
  };
  return { ...q, id: uuid(n), status: "active" as const, createdBy: uuid(2), createdAt: time, updatedAt: time, allowedActions: ["read" as const] };
}
function record(body: PaperBody, id = uuid(50)): PaperSaveResult {
  const items = body.items.map((item, i) => ({ ...item, paperItemId: item.paperItemId ?? uuid(100 + i) }));
  return { paper: { ...body, items, id, createdBy: uuid(2), status: "draft", questionCount: items.length, fullScore: items.reduce((s, i) => s + Math.round(i.score * 100), 0) / 100, createdAt: time, updatedAt: time, allowedActions: ["read", "edit", "copy", "archive", "delete"] }, itemIdMap: body.items.flatMap((item, i) => item.paperItemId === null ? [{ clientItemKey: item.clientItemKey, paperItemId: items[i]!.paperItemId }] : []) };
}

let scope: EffectScope;
beforeEach(() => {
  vi.spyOn(console, "warn").mockImplementation(() => {});
  ctx.confirm.mockReset().mockResolvedValue(true);
  ctx.allow.mockReset().mockResolvedValue(true);
  ctx.replace.mockReset().mockResolvedValue(undefined);
  ctx.push.mockReset().mockResolvedValue(undefined);
  ctx.route = reactive({ params: {} as Record<string, string>, query: {} as Record<string, string>, path: "/live/teacher/papers/new", fullPath: "/live/teacher/papers/new" });
  ctx.session = reactive({ principalKey: "teacher:teacher", user: { id: "teacher" }, scopeEpoch: 1, checking: false, busy: false, error: "", state: { authenticated: true } });
  ctx.api = { get: vi.fn(), create: vi.fn(), update: vi.fn(), copy: vi.fn(), archive: vi.fn(), remove: vi.fn(), assemblyScope: vi.fn(), assemblyDraw: vi.fn() };
  ctx.questions = { get: vi.fn(), upload: vi.fn() };
  ctx.knowledge = { list: vi.fn() };
  ctx.historyState = {};
  scope = effectScope();
});
afterEach(() => { scope.stop(); vi.restoreAllMocks(); });
async function flush() { await Promise.resolve(); await Promise.resolve(); await nextTick(); }

describe("组卷统计、步骤和自动组卷", () => {
  it("同一题关联两课不增加总题数，步骤随选题和保存变化", () => {
    const first = itemFromQuestion(question(1), "one");
    const second = itemFromQuestion(question(2), "two");
    second.question.content.knowledgeGroups!.lessons.push(node({ id: uuid(13), nodeType: "lesson", name: "第三课", parentId: uuid(11) }));
    const counts = paperKnowledgeCounts([first, second] as DraftPaperItem[]);
    expect(counts.totalQuestions).toBe(2);
    expect(counts.units).toEqual([{ id: uuid(11), name: "第一单元", count: 2 }]);
    expect(counts.lessons.map((row) => row.name).sort()).toEqual(["第一课", "第二课", "第三课"].sort());
    expect(paperStepState({ itemCount: 0, dirty: true, isNew: true, saved: false, published: false }).find((step) => step.current)?.label).toBe("选题");
    expect(paperStepState({ itemCount: 2, dirty: true, isNew: true, saved: false, published: false }).find((step) => step.current)?.label).toBe("调整顺序和分值");
    expect(paperStepState({ itemCount: 2, dirty: false, isNew: false, saved: true, published: false }).find((step) => step.key === "publish")?.current).toBe(true);
  });

  it("题库行显示最近用过卷名，组卷筛选可隐藏这些题", () => {
    expect(read("../src/live/questions/QuestionBankRow.vue")).toContain("最近用过 ·《${props.row.recentlyUsed.paperTitle}》");
    expect(read("../src/live/questions/QuestionBankBrowser.vue")).toContain("隐藏最近用过");
    expect(read("../src/live/questions/bank-browser-flow.ts")).toContain("hideRecentlyUsed: true");
    expect(read("../src/live/questions/bank-browser-flow.ts")).toContain("includeRecentlyUsed: true");
    expect(read("../src/live/papers/PaperListPage.vue")).toContain("taughtGrades.value.length === 1");
    expect(read("../src/live/papers/PaperInfoDialog.vue")).toContain("手动选题");
    expect(read("../src/live/papers/PaperInfoDialog.vue")).toContain("自动组卷");
    expect(read("../src/live/papers/AutoAssemblyDrawer.vue")).toContain("锁定");
    expect(read("../src/live/papers/AutoAssemblyDrawer.vue")).toContain("更换这题");
    expect(read("../src/live/papers/AutoAssemblyDrawer.vue")).toContain("重抽未锁定题");
    expect(read("../src/live/papers/AutoAssemblyDrawer.vue")).toContain("加入试卷");
    expect(read("../src/live/questions/bank-browser-flow.ts")).toContain("item.gradeLevel === grade");
  });

  it("关闭自动组卷不改试卷，锁定后可更换和重抽，加入后才能保存", async () => {
    ctx.historyState.qingjuanNewPaper = { title: "科学练习", subject: "科学", description: "", gradeLevel: 5 };
    ctx.historyState.qingjuanNewPaperOwner = ctx.session.principalKey;
    const editor = scope.run(usePaperEditor)!;
    expect(editor.draft.items).toHaveLength(0);

    const book = node({ id: uuid(10), nodeType: "book", name: "五年级科学上册", subject: "科学", gradeLevel: 5 });
    const unit = node({ id: uuid(11), nodeType: "unit", name: "第一单元", parentId: book.id });
    const lesson = node({ id: uuid(12), nodeType: "lesson", name: "第一课", parentId: unit.id });
    ctx.knowledge.list.mockResolvedValue({ items: [book, unit, lesson], permissions: { canManage: false } });
    ctx.api.assemblyScope.mockImplementation(async (body: { totalCount?: number | null }) => ({
      usableCount: 3, maxCount: 3,
      lessons: [{ lessonId: lesson.id, lessonName: lesson.name, unitId: unit.id, unitName: unit.name, usableCount: 3 }],
      allocation: body.totalCount ? [{ lessonId: lesson.id, count: 2 }] : null,
    }));
    const drawn = [
      { questionId: uuid(1), lessonId: lesson.id, lessonName: lesson.name, unitId: unit.id, unitName: unit.name, questionType: "essay", stemPreview: "来源题1", defaultScore: 2, recentlyUsed: { paperId: uuid(70), paperTitle: "上周练习" } },
      { questionId: uuid(2), lessonId: lesson.id, lessonName: lesson.name, unitId: unit.id, unitName: unit.name, questionType: "essay", stemPreview: "来源题2", defaultScore: 2, recentlyUsed: null },
    ];
    ctx.api.assemblyDraw.mockResolvedValue({ items: drawn, total: 2 });

    const flow = scope.run(() => useAutoAssembly({
      subject: () => "科学",
      gradeLevel: () => 5,
      paperId: () => "",
      excludeIds: () => editor.draft.items.map((item) => item.sourceQuestionId!).filter(Boolean),
    }))!;
    await flow.openDrawer();
    flow.unitIds.value = [unit.id];
    flow.totalCount.value = 2;
    await flow.refreshScope();
    await flush();
    expect(flow.bookId.value).toBe(book.id);
    await flow.startDraw();
    expect(flow.step.value).toBe("preview");
    expect(flow.drawn.value).toHaveLength(2);
    flow.toggleLock(uuid(1));
    expect(flow.locked.value.has(uuid(1))).toBe(true);

    ctx.api.assemblyDraw.mockResolvedValueOnce({ items: [{ ...drawn[1], questionId: uuid(3), stemPreview: "来源题3" }, drawn[0]], total: 2 });
    await flow.swap(drawn[1]!);
    expect(ctx.api.assemblyDraw).toHaveBeenLastCalledWith(expect.objectContaining({ replaceQuestionId: uuid(2), lockedQuestions: [{ questionId: uuid(1), lessonId: lesson.id }], keepQuestions: [] }), expect.any(AbortSignal));
    expect(flow.drawn.value.map((item) => item.questionId)).toEqual([uuid(1), uuid(3)]);
    expect(flow.locked.value.has(uuid(1))).toBe(true);
    ctx.api.assemblyDraw.mockResolvedValueOnce({ items: drawn, total: 2 });
    await flow.redraw();
    expect(ctx.api.assemblyDraw).toHaveBeenLastCalledWith(expect.objectContaining({ lockedQuestions: [{ questionId: uuid(1), lessonId: lesson.id }] }), expect.any(AbortSignal));

    flow.close();
    expect(editor.draft.items).toHaveLength(0);

    ctx.questions.get.mockImplementation((id: string) => Promise.resolve(question(Number(id.slice(-12)))));
    await editor.addAssembled(drawn, "3");
    expect(editor.draft.items.map((item) => item.sourceQuestionId)).toEqual([uuid(1), uuid(2)]);
    expect(editor.draft.items.every((item) => item.scoreInput === "3")).toBe(true);
    const saved = record(serializePaper(editor.draft));
    ctx.api.create.mockResolvedValue(saved);
    expect(await editor.save(false)).toBe(true);
    expect(ctx.api.create).toHaveBeenCalledTimes(1);
  });

  it("抽题失败保留设置，题量不足时给出最多可抽数量", async () => {
    const book = node({ id: uuid(10), nodeType: "book", name: "五年级科学上册", subject: "科学", gradeLevel: 5 });
    const unit = node({ id: uuid(11), nodeType: "unit", name: "第一单元", parentId: book.id });
    const lesson = node({ id: uuid(12), nodeType: "lesson", name: "第一课", parentId: unit.id });
    ctx.knowledge.list.mockResolvedValue({ items: [book, unit, lesson], permissions: { canManage: false } });
    ctx.api.assemblyScope.mockImplementation(async (body: { totalCount?: number | null }) => ({
      usableCount: 1, maxCount: 1,
      lessons: [{ lessonId: lesson.id, lessonName: lesson.name, unitId: unit.id, unitName: unit.name, usableCount: 1 }],
      allocation: body.totalCount ? [{ lessonId: lesson.id, count: 1 }] : null,
    }));
    const flow = scope.run(() => useAutoAssembly({ subject: () => "科学", gradeLevel: () => 5, paperId: () => "", excludeIds: () => [] }))!;
    await flow.openDrawer();
    flow.unitIds.value = [unit.id];
    flow.totalCount.value = 4;
    await flow.refreshScope();
    await flow.startDraw();
    expect(flow.error.value).toContain("最多抽取1道");
    expect(flow.maxCount.value).toBe(1);
    expect(flow.usableCount.value).toBe(1);
    expect(flow.lessonCounts.value[lesson.id]).toBe(1);
    expect(flow.step.value).toBe("settings");
    expect(flow.totalCount.value).toBe(4);
    ctx.api.assemblyDraw.mockRejectedValue(new LiveApiError(422, "VALIDATION_ERROR", "invalid", undefined, [{ field: "lessonCounts", code: "too_few", message: "所选范围目前最多可抽取1道题。" }]));
    flow.totalCount.value = 1;
    await flow.refreshScope();
    await flow.startDraw();
    expect(flow.error.value).toContain("最多可抽取1道题");
    expect(flow.step.value).toBe("settings");
  });
});
