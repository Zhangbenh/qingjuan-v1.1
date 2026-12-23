import { computed, ref, shallowRef } from "vue";
import { LiveApiError, StaleSessionError, liveErrorMessage } from "../http";
import { useKnowledgeApi } from "../knowledge/api";
import type { KnowledgeNode } from "../knowledge/types";
import { validateScoreText } from "../questions/model";
import { usePaperApi } from "./api";
import { allocationNotice, catalogMap, scopeSummary } from "./scope-selection";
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
  const books = shallowRef<KnowledgeNode[]>([]);
  const lessonIds = ref<string[]>([]);
  const totalCount = ref(10), scoreEach = ref("2");
  const scopeLessons = shallowRef<AutoAssemblyLesson[]>([]), usableCount = ref(0), maxCount = ref(0);
  const lessonCounts = ref<Record<string, number>>({});
  const drawn = shallowRef<AutoAssemblyDrawItem[]>([]);
  const locked = ref(new Set<string>());
  const loading = ref(false), drawing = ref(false), error = ref(""), catalogError = ref(""), notice = ref("");
  let sequence = 0, controller: AbortController | undefined;
  let countTimer: ReturnType<typeof setTimeout> | undefined;
  let pendingManual = false;
  let applyingAllocation = false;
  let scopeRunning = false;
  let scopeQueued: boolean | null = null;
  let scopeTask: Promise<void> | null = null;

  const selectedLessonIds = computed(() => lessonIds.value);
  const countSum = computed(() => Object.values(lessonCounts.value).reduce((sum, value) => sum + value, 0));
  const lockedRows = computed(() => drawn.value.filter((row) => locked.value.has(row.questionId)));
  const lockedCount = computed(() => lockedRows.value.length);
  const nodes = computed(() => catalogMap(catalog.value));
  const summaryLine = computed(() => selectedLessonIds.value.length ? scopeSummary(selectedLessonIds.value, nodes.value, usableCount.value) : "");
  const allocationHint = computed(() => allocationNotice(scopeLessons.value, lessonCounts.value, totalCount.value));

  function lockedPayload() {
    return lockedRows.value.map((row) => ({ questionId: row.questionId, lessonId: row.lessonId }));
  }
  function lockedCountFor(lessonId: string) {
    return lockedRows.value.filter((row) => row.lessonId === lessonId).length;
  }
  function droppedLocks(nextLessonIds: string[]) {
    const allowed = new Set(nextLessonIds);
    return lockedRows.value.filter((row) => !allowed.has(row.lessonId));
  }
  function clearTimers() {
    if (countTimer) { clearTimeout(countTimer); countTimer = undefined; }
  }
  function resetPreview() {
    drawn.value = [];
    locked.value = new Set();
    step.value = "settings";
  }
  function close() {
    sequence++;
    scopeQueued = null;
    scopeTask = null;
    controller?.abort();
    controller = undefined;
    clearTimers();
    open.value = false;
    loading.value = false;
    drawing.value = false;
    resetPreview();
    error.value = "";
    notice.value = "";
  }
  async function loadCatalog() {
    catalogError.value = "";
    try {
      const result = await knowledge.list();
      catalog.value = result.items;
      books.value = catalog.value.filter((node) => node.nodeType === "book" && node.subject === options.subject());
    } catch (failure) {
      if (!(failure instanceof StaleSessionError)) catalogError.value = liveErrorMessage(failure);
    }
  }
  async function openDrawer() {
    open.value = true;
    error.value = "";
    notice.value = "";
    if (!catalog.value.length) await loadCatalog();
  }
  function applyAllocation(allocation: LessonCount[] | null | undefined) {
    if (!allocation) return;
    applyingAllocation = true;
    lessonCounts.value = Object.fromEntries(allocation.map((item) => [item.lessonId, item.count]));
    applyingAllocation = false;
  }
  async function refreshScope(manual = false) {
    if (!selectedLessonIds.value.length) {
      sequence++;
      scopeQueued = null;
      scopeLessons.value = [];
      usableCount.value = 0;
      maxCount.value = 0;
      lessonCounts.value = {};
      if (!scopeRunning) loading.value = false;
      return;
    }
    sequence++;
    loading.value = true;
    error.value = "";
    if (scopeRunning) {
      scopeQueued = manual;
      await scopeTask;
      return;
    }
    scopeTask = drainScope(manual).finally(() => { scopeTask = null; });
    await scopeTask;
  }
  async function drainScope(manual: boolean) {
    scopeRunning = true;
    try {
      let nextManual = manual;
      while (open.value && selectedLessonIds.value.length) {
        const ticket = sequence;
        scopeQueued = null;
        await runScopeOnce(nextManual, ticket);
        if (scopeQueued === null) break;
        nextManual = scopeQueued;
      }
    } finally {
      scopeRunning = false;
      if (scopeQueued !== null && open.value && selectedLessonIds.value.length) {
        const queued = scopeQueued;
        scopeQueued = null;
        scopeRunning = true;
        await drainScope(queued);
      } else if (!scopeQueued) {
        loading.value = false;
      }
    }
  }
  async function runScopeOnce(manual: boolean, ticket: number) {
    const abort = new AbortController();
    controller = abort;
    try {
      const lessonIdsNow = selectedLessonIds.value.slice();
      const counts = manual
        ? lessonIdsNow.map((lessonId) => ({ lessonId, count: lessonCounts.value[lessonId] ?? 0 }))
        : undefined;
      const base = {
        subject: options.subject(),
        lessonIds: lessonIdsNow,
        excludeQuestionIds: options.excludeIds(),
        exceptPaperId: options.paperId() || null,
        lockedQuestions: lockedPayload(),
      };
      const summary = await api.assemblyScope(base, abort.signal);
      if (ticket !== sequence) return;
      scopeLessons.value = summary.lessons;
      usableCount.value = summary.usableCount;
      maxCount.value = summary.maxCount;
      if (totalCount.value < lockedCount.value) totalCount.value = lockedCount.value;
      if (totalCount.value > summary.maxCount) {
        error.value = `所选范围目前只有${summary.maxCount}道可用题，最多抽取${summary.maxCount}道。`;
        if (summary.maxCount > 0) {
          const feasible = await api.assemblyScope({ ...base, totalCount: summary.maxCount }, abort.signal);
          if (ticket !== sequence) return;
          scopeLessons.value = feasible.lessons;
          usableCount.value = feasible.usableCount;
          maxCount.value = feasible.maxCount;
          applyAllocation(feasible.allocation);
        } else {
          lessonCounts.value = Object.fromEntries(summary.lessons.map((item) => [item.lessonId, 0]));
        }
        return;
      }
      const result = await api.assemblyScope({
        ...base,
        totalCount: manual ? countSum.value || totalCount.value : totalCount.value,
        ...(counts ? { lessonCounts: counts } : {}),
      }, abort.signal);
      if (ticket !== sequence) return;
      scopeLessons.value = result.lessons;
      usableCount.value = result.usableCount;
      maxCount.value = result.maxCount;
      if (!manual) applyAllocation(result.allocation);
    } catch (failure) {
      if (ticket === sequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = assemblyErrorMessage(failure);
    }
  }
  function scheduleScope(manual = false) {
    clearTimers();
    pendingManual = manual;
    loading.value = true;
    countTimer = setTimeout(() => { countTimer = undefined; void refreshScope(pendingManual); }, 280);
  }
  function setLessonIds(ids: string[]) {
    const dropped = droppedLocks(ids);
    if (dropped.length) {
      notice.value = `取消勾选后将去掉已锁定的题目：${dropped.map((row) => row.stemPreview || "图片题干").join("、")}`;
      const nextLocked = new Set(locked.value);
      for (const row of dropped) nextLocked.delete(row.questionId);
      locked.value = nextLocked;
      drawn.value = drawn.value.filter((row) => !dropped.some((item) => item.questionId === row.questionId));
    } else if (notice.value.startsWith("取消勾选后将去掉")) notice.value = "";
    lessonIds.value = ids;
    void refreshScope();
  }
  function setTotalCount(value: number) {
    const next = Math.max(lockedCount.value || 1, Math.min(999, Number(value) || 1));
    if (next === totalCount.value) return;
    totalCount.value = next;
    scheduleScope(false);
  }
  function setLessonCount(lessonId: string, value: number) {
    const floor = lockedCountFor(lessonId);
    const lesson = scopeLessons.value.find((item) => item.lessonId === lessonId);
    const next = Math.max(floor, Math.min(lesson?.usableCount ?? 0, Number(value) || 0));
    if (next === (lessonCounts.value[lessonId] ?? 0)) return;
    lessonCounts.value = { ...lessonCounts.value, [lessonId]: next };
    totalCount.value = Math.max(1, Object.values(lessonCounts.value).reduce((sum, item) => sum + item, 0));
    scheduleScope(true);
  }
  async function waitForScope() {
    if (countTimer) {
      const manual = pendingManual;
      clearTimers();
      await refreshScope(manual);
    }
    const started = Date.now();
    while ((loading.value || scopeRunning) && Date.now() - started < 15000) {
      await new Promise((resolve) => setTimeout(resolve, 40));
    }
  }
  async function startDraw() {
    await waitForScope();
    if (loading.value || scopeRunning) return;
    if (selectedLessonIds.value.length && !scopeLessons.value.length) {
      await refreshScope();
      if (loading.value || !scopeLessons.value.length) return;
    }
    const scoreError = validateScoreText(scoreEach.value).replace("默认分值", "每题分值");
    if (scoreError) {
      error.value = scoreError;
      return;
    }
    if (!selectedLessonIds.value.length) {
      error.value = "请先选择出题范围。";
      return;
    }
    if (totalCount.value > maxCount.value) {
      error.value = `所选范围目前只有${maxCount.value}道可用题，最多抽取${maxCount.value}道。`;
      return;
    }
    if (countSum.value !== totalCount.value) {
      error.value = "各课时题数之和须等于本次抽题总数。";
      return;
    }
    await runDraw({
      lessonCounts: selectedLessonIds.value.map((lessonId) => ({ lessonId, count: lessonCounts.value[lessonId] ?? 0 })),
      lockedQuestions: lockedPayload(),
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
    loading.value = false;
    error.value = "";
    const previous = drawn.value.slice();
    try {
      const result = await api.assemblyDraw({
        subject: options.subject(),
        excludeQuestionIds: options.excludeIds(),
        exceptPaperId: options.paperId() || null,
        ...extra,
      }, abort.signal);
      if (ticket !== sequence) return;
      drawn.value = previous.length ? keepPreviewOrder(previous, result.items, extra.replaceQuestionId) : result.items;
    } catch (failure) {
      if (ticket === sequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = assemblyErrorMessage(failure);
    } finally {
      if (controller === abort) drawing.value = false;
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
      lockedQuestions: lockedPayload(),
      keepQuestions: keep,
      replaceQuestionId: item.questionId,
      replaceLessonId: item.lessonId,
    });
  }
  async function redraw() {
    await runDraw({
      lessonCounts: selectedLessonIds.value.map((lessonId) => ({ lessonId, count: lessonCounts.value[lessonId] ?? 0 })),
      lockedQuestions: lockedPayload(),
    });
  }
  function backToSettings() {
    step.value = "settings";
    error.value = "";
  }

  return {
    open, step, catalog, books, lessonIds, totalCount, scoreEach,
    scopeLessons, usableCount, maxCount, lessonCounts, drawn, locked, loading, drawing, error, catalogError, notice,
    selectedLessonIds, countSum, lockedCount, summaryLine, allocationHint, applyingAllocation: () => applyingAllocation,
    openDrawer, close, loadCatalog, refreshScope, setLessonIds, setTotalCount, setLessonCount, startDraw, toggleLock, swap, redraw, backToSettings, resetPreview,
  };
}
