import { computed, ref, shallowRef } from "vue";
import { LiveApiError, StaleSessionError, liveErrorMessage } from "../http";
import { useKnowledgeApi } from "../knowledge/api";
import type { KnowledgeNode } from "../knowledge/types";
import { validateScoreText } from "../questions/model";
import { usePaperApi } from "./api";
import type { AutoAssemblyDrawItem, AutoAssemblyLesson, LessonCount } from "./types";

export function assemblyErrorMessage(failure: unknown) {
  if (failure instanceof LiveApiError && failure.fieldErrors?.length) return failure.fieldErrors.map((item) => item.message).join("；");
  return liveErrorMessage(failure);
}

export function useAutoAssembly(options: {
  subject: () => string;
  gradeLevel: () => number | null | undefined;
  paperId: () => string;
  excludeIds: () => string[];
}) {
  const api = usePaperApi(), knowledge = useKnowledgeApi();
  const open = ref(false), step = ref<"settings" | "preview">("settings");
  const catalog = shallowRef<KnowledgeNode[]>([]);
  const books = shallowRef<KnowledgeNode[]>([]), units = shallowRef<KnowledgeNode[]>([]), lessons = shallowRef<KnowledgeNode[]>([]);
  const bookId = ref(""), unitIds = ref<string[]>([]), lessonIds = ref<string[]>([]);
  const totalCount = ref(10), scoreEach = ref("2");
  const scopeLessons = shallowRef<AutoAssemblyLesson[]>([]), usableCount = ref(0), maxCount = ref(0);
  const lessonCounts = ref<Record<string, number>>({});
  const drawn = shallowRef<AutoAssemblyDrawItem[]>([]);
  const locked = ref(new Set<string>());
  const loading = ref(false), drawing = ref(false), error = ref(""), catalogError = ref("");
  let sequence = 0, controller: AbortController | undefined;

  const selectedLessonIds = computed(() => {
    const scoped = unitIds.value.length
      ? lessons.value.filter((lesson) => unitIds.value.includes(lesson.parentId ?? ""))
      : lessons.value;
    if (lessonIds.value.length) return lessonIds.value.filter((id) => scoped.some((lesson) => lesson.id === id));
    if (!unitIds.value.length) return [];
    return scoped.map((lesson) => lesson.id);
  });
  const countSum = computed(() => Object.values(lessonCounts.value).reduce((sum, value) => sum + value, 0));

  function resetPreview() {
    drawn.value = [];
    locked.value = new Set();
    step.value = "settings";
  }
  function close() {
    sequence++;
    controller?.abort();
    open.value = false;
    resetPreview();
    error.value = "";
  }
  async function loadCatalog() {
    catalogError.value = "";
    try {
      const result = await knowledge.list();
      catalog.value = result.items;
      books.value = catalog.value.filter((node) => node.nodeType === "book" && node.subject === options.subject());
      const grade = options.gradeLevel();
      const preferred = books.value.find((book) => grade && book.gradeLevel === grade) ?? books.value[0];
      bookId.value = preferred?.id ?? "";
      unitIds.value = [];
      lessonIds.value = [];
      syncScopeNodes();
    } catch (failure) {
      if (!(failure instanceof StaleSessionError)) catalogError.value = liveErrorMessage(failure);
    }
  }
  function syncScopeNodes() {
    units.value = catalog.value.filter((node) => node.nodeType === "unit" && node.parentId === bookId.value);
    const unitSet = new Set(units.value.map((unit) => unit.id));
    lessons.value = catalog.value.filter((node) => node.nodeType === "lesson" && unitSet.has(node.parentId ?? ""));
    unitIds.value = unitIds.value.filter((id) => unitSet.has(id));
    const allowedLessons = new Set((unitIds.value.length ? lessons.value.filter((lesson) => unitIds.value.includes(lesson.parentId ?? "")) : lessons.value).map((lesson) => lesson.id));
    lessonIds.value = lessonIds.value.filter((id) => allowedLessons.has(id));
  }
  function changeBook() {
    unitIds.value = [];
    lessonIds.value = [];
    syncScopeNodes();
  }
  async function openDrawer() {
    open.value = true;
    error.value = "";
    if (!books.value.length) await loadCatalog();
    else syncScopeNodes();
  }
  async function refreshScope(manual = false) {
    if (!bookId.value || !selectedLessonIds.value.length) {
      scopeLessons.value = [];
      usableCount.value = 0;
      maxCount.value = 0;
      return;
    }
    controller?.abort();
    const abort = new AbortController();
    controller = abort;
    const ticket = ++sequence;
    loading.value = true;
    error.value = "";
    try {
      const counts = manual
        ? selectedLessonIds.value.map((lessonId) => ({ lessonId, count: lessonCounts.value[lessonId] ?? 0 }))
        : undefined;
      const base = {
        subject: options.subject(),
        bookId: bookId.value,
        lessonIds: selectedLessonIds.value,
        excludeQuestionIds: options.excludeIds(),
        exceptPaperId: options.paperId() || null,
      };
      const summary = await api.assemblyScope(base, abort.signal);
      if (ticket !== sequence) return;
      scopeLessons.value = summary.lessons;
      usableCount.value = summary.usableCount;
      maxCount.value = summary.maxCount;
      if (totalCount.value > summary.maxCount) {
        error.value = `所选范围目前只有${summary.maxCount}道可用题，最多抽取${summary.maxCount}道。`;
        if (summary.maxCount > 0) {
          const feasible = await api.assemblyScope({ ...base, totalCount: summary.maxCount }, abort.signal);
          if (ticket !== sequence) return;
          scopeLessons.value = feasible.lessons;
          usableCount.value = feasible.usableCount;
          maxCount.value = feasible.maxCount;
          if (feasible.allocation) lessonCounts.value = Object.fromEntries(feasible.allocation.map((item) => [item.lessonId, item.count]));
        } else {
          lessonCounts.value = Object.fromEntries(summary.lessons.map((item) => [item.lessonId, 0]));
        }
        return;
      }
      const result = await api.assemblyScope({
        ...base,
        totalCount: totalCount.value,
        ...(counts ? { lessonCounts: counts } : {}),
      }, abort.signal);
      if (ticket !== sequence) return;
      scopeLessons.value = result.lessons;
      usableCount.value = result.usableCount;
      maxCount.value = result.maxCount;
      if (result.allocation) lessonCounts.value = Object.fromEntries(result.allocation.map((item) => [item.lessonId, item.count]));
    } catch (failure) {
      if (ticket === sequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = assemblyErrorMessage(failure);
    } finally {
      if (ticket === sequence) loading.value = false;
    }
  }
  async function startDraw() {
    const scoreError = validateScoreText(scoreEach.value).replace("默认分值", "每题分值");
    if (scoreError) {
      error.value = scoreError;
      return;
    }
    if (totalCount.value > maxCount.value) {
      error.value = `所选范围目前只有${maxCount.value}道可用题，最多抽取${maxCount.value}道。`;
      return;
    }
    if (countSum.value !== totalCount.value) {
      error.value = "各课题数之和须等于本次抽题总数。";
      return;
    }
    await runDraw({
      lessonCounts: selectedLessonIds.value.map((lessonId) => ({ lessonId, count: lessonCounts.value[lessonId] ?? 0 })),
    });
    if (!error.value) step.value = "preview";
  }
  function keepPreviewOrder(previous: AutoAssemblyDrawItem[], next: AutoAssemblyDrawItem[], replaceId?: string) {
    const remaining = new Map(next.map((row) => [row.questionId, row]));
    const ordered: AutoAssemblyDrawItem[] = [];
    for (const row of previous) {
      if (replaceId && row.questionId === replaceId) {
        const replacement = next.find((item) => !previous.some((old) => old.questionId === item.questionId));
        if (replacement) {
          ordered.push(replacement);
          remaining.delete(replacement.questionId);
        }
        continue;
      }
      const kept = remaining.get(row.questionId);
      if (kept) {
        ordered.push(kept);
        remaining.delete(row.questionId);
      } else if (!replaceId) {
        const unlocked = next.find((item) => remaining.has(item.questionId) && !locked.value.has(item.questionId));
        if (unlocked) {
          ordered.push(unlocked);
          remaining.delete(unlocked.questionId);
        }
      }
    }
    for (const row of next) if (remaining.has(row.questionId)) ordered.push(row);
    return ordered;
  }
  async function runDraw(extra: { lessonCounts: LessonCount[]; lockedQuestions?: { questionId: string; lessonId: string }[]; keepQuestions?: { questionId: string; lessonId: string }[]; replaceQuestionId?: string; replaceLessonId?: string }) {
    controller?.abort();
    const abort = new AbortController();
    controller = abort;
    const ticket = ++sequence;
    drawing.value = true;
    error.value = "";
    const previous = drawn.value.slice();
    try {
      const result = await api.assemblyDraw({
        subject: options.subject(),
        bookId: bookId.value,
        excludeQuestionIds: options.excludeIds(),
        exceptPaperId: options.paperId() || null,
        ...extra,
      }, abort.signal);
      if (ticket !== sequence) return;
      drawn.value = previous.length ? keepPreviewOrder(previous, result.items, extra.replaceQuestionId) : result.items;
    } catch (failure) {
      if (ticket === sequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = assemblyErrorMessage(failure);
    } finally {
      if (ticket === sequence) drawing.value = false;
    }
  }
  function toggleLock(questionId: string) {
    const next = new Set(locked.value);
    if (!next.delete(questionId)) next.add(questionId);
    locked.value = next;
  }
  async function swap(item: AutoAssemblyDrawItem) {
    const keep = drawn.value.filter((row) => row.questionId !== item.questionId && !locked.value.has(row.questionId)).map((row) => ({ questionId: row.questionId, lessonId: row.lessonId }));
    await runDraw({
      lessonCounts: selectedLessonIds.value.map((lessonId) => ({ lessonId, count: lessonCounts.value[lessonId] ?? 0 })),
      lockedQuestions: [...locked.value].flatMap((id) => {
        const row = drawn.value.find((item) => item.questionId === id);
        return row ? [{ questionId: row.questionId, lessonId: row.lessonId }] : [];
      }),
      keepQuestions: keep,
      replaceQuestionId: item.questionId,
      replaceLessonId: item.lessonId,
    });
  }
  async function redraw() {
    const lockedRows = drawn.value.filter((row) => locked.value.has(row.questionId)).map((row) => ({ questionId: row.questionId, lessonId: row.lessonId }));
    await runDraw({
      lessonCounts: selectedLessonIds.value.map((lessonId) => ({ lessonId, count: lessonCounts.value[lessonId] ?? 0 })),
      lockedQuestions: lockedRows,
    });
  }
  function backToSettings() {
    step.value = "settings";
    error.value = "";
  }

  return {
    open, step, books, units, lessons, bookId, unitIds, lessonIds, totalCount, scoreEach,
    scopeLessons, usableCount, maxCount, lessonCounts, drawn, locked, loading, drawing, error, catalogError,
    selectedLessonIds, countSum, openDrawer, close, loadCatalog, syncScopeNodes, changeBook, refreshScope, startDraw, toggleLock, swap, redraw, backToSettings, resetPreview,
  };
}
