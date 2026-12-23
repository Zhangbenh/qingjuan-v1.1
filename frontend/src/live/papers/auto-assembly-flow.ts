import { computed, ref, shallowRef } from "vue";
import { LiveApiError, StaleSessionError, liveErrorMessage } from "../http";
import { useKnowledgeApi } from "../knowledge/api";
import type { KnowledgeNode } from "../knowledge/types";
import { validateScoreText } from "../questions/model";
import { usePaperApi } from "./api";
import { allocationNotice, catalogMap, scopeSummary } from "./scope-selection";
import type { AutoAssemblyDrawItem, AutoAssemblyLesson, LessonCount } from "./types";

const SCOPE_FAIL_MESSAGE = "可用题数没有统计成功，请重试。";
const SCOPE_TIMEOUT_MS = 20_000;

export function assemblyErrorMessage(failure: unknown) {
  if (failure instanceof LiveApiError && failure.fieldErrors?.length) return failure.fieldErrors.map((item) => item.message).join("；");
  return liveErrorMessage(failure);
}

function scopeFailureMessage(failure: unknown) {
  if (failure instanceof LiveApiError && failure.fieldErrors?.length) return assemblyErrorMessage(failure);
  if (failure instanceof LiveApiError && failure.status >= 400 && failure.status < 500) return assemblyErrorMessage(failure);
  return SCOPE_FAIL_MESSAGE;
}

function scopeRequestSignal(controller: AbortController) {
  if (typeof AbortSignal.any === "function" && typeof AbortSignal.timeout === "function") {
    return AbortSignal.any([controller.signal, AbortSignal.timeout(SCOPE_TIMEOUT_MS)]);
  }
  return controller.signal;
}

function readCount(value: number | string | null | undefined) {
  if (value == null || value === "") return null;
  const next = Number(value);
  return Number.isFinite(next) ? next : null;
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
  const totalCount = ref<number | null>(10), scoreEach = ref("2");
  const scopeLessons = shallowRef<AutoAssemblyLesson[]>([]), usableCount = ref(0), maxCount = ref(0);
  const lessonCounts = ref<Record<string, number>>({});
  const drawn = shallowRef<AutoAssemblyDrawItem[]>([]);
  const locked = ref(new Set<string>());
  const loading = ref(false), drawing = ref(false), error = ref(""), catalogError = ref(""), notice = ref("");
  const scopeReady = ref(false), scopeFailed = ref(false);
  let sequence = 0, scopeController: AbortController | undefined, drawController: AbortController | undefined;
  let countTimer: ReturnType<typeof setTimeout> | undefined;
  let pendingManual = false;
  let applyingAllocation = false;
  let scopeRunning = false;
  let scopeQueued: boolean | null = null;
  let scopeTask: Promise<void> | null = null;
  let confirmedLessonKey = "";

  const selectedLessonIds = computed(() => lessonIds.value);
  const countSum = computed(() => Object.values(lessonCounts.value).reduce((sum, value) => sum + value, 0));
  const lockedRows = computed(() => drawn.value.filter((row) => locked.value.has(row.questionId)));
  const lockedCount = computed(() => lockedRows.value.length);
  const nodes = computed(() => catalogMap(catalog.value));
  const totalFilled = computed(() => totalCount.value != null && totalCount.value >= 1);
  const summaryLine = computed(() => selectedLessonIds.value.length && scopeReady.value ? scopeSummary(selectedLessonIds.value, nodes.value, usableCount.value) : "");
  const allocationHint = computed(() => scopeReady.value ? allocationNotice(scopeLessons.value, lessonCounts.value, totalCount.value) : "");
  const drawBlockReason = computed(() => {
    if (drawing.value) return "";
    if (loading.value || (selectedLessonIds.value.length && !scopeReady.value && !scopeFailed.value)) return "正在统计可用题目…";
    if (scopeFailed.value) return SCOPE_FAIL_MESSAGE;
    if (!selectedLessonIds.value.length) return "请先勾选出题范围。";
    if (!totalFilled.value) return "请填写题目数量";
    if (maxCount.value <= 0) return "所选范围暂无可用题。";
    if (lockedCount.value > maxCount.value) return `已锁定${lockedCount.value}道题，但所选范围只有${maxCount.value}道可用题。`;
    if ((totalCount.value ?? 0) > maxCount.value) return `所选范围只有${maxCount.value}道可用题，请把题目数量调整到不超过${maxCount.value}。`;
    if (countSum.value !== totalCount.value) return "各课时题数之和须等于本次抽题总数。";
    const scoreError = validateScoreText(scoreEach.value).replace("默认分值", "每题分值");
    if (scoreError) return scoreError;
    return "";
  });

  function lessonKey(ids = selectedLessonIds.value) {
    return ids.join();
  }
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
  function clearScopeResult() {
    scopeReady.value = false;
    scopeLessons.value = [];
    usableCount.value = 0;
    maxCount.value = 0;
    confirmedLessonKey = "";
  }
  function markScopeFailed(failure: unknown) {
    scopeFailed.value = true;
    scopeReady.value = false;
    error.value = scopeFailureMessage(failure);
    if (lessonKey() !== confirmedLessonKey) {
      scopeLessons.value = [];
      usableCount.value = 0;
      maxCount.value = 0;
    }
  }
  function close() {
    sequence++;
    scopeQueued = null;
    scopeTask = null;
    scopeController?.abort();
    drawController?.abort();
    scopeController = undefined;
    drawController = undefined;
    clearTimers();
    open.value = false;
    loading.value = false;
    drawing.value = false;
    resetPreview();
    error.value = "";
    notice.value = "";
    scopeFailed.value = false;
    clearScopeResult();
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
    const sum = allocation.reduce((total, item) => total + item.count, 0);
    if (totalFilled.value) totalCount.value = sum;
    applyingAllocation = false;
  }
  function zeroLessonCounts(lessons: AutoAssemblyLesson[]) {
    applyingAllocation = true;
    lessonCounts.value = Object.fromEntries(lessons.map((item) => [item.lessonId, lockedCountFor(item.lessonId)]));
    applyingAllocation = false;
  }
  function clampTotalToUsable(max: number) {
    if (!totalFilled.value || max <= 0 || (totalCount.value ?? 0) <= max) return false;
    if (max < lockedCount.value) return false;
    totalCount.value = max;
    if (!notice.value.startsWith("取消勾选后将去掉")) {
      notice.value = `所选范围只有${max}道可用题，题目数量已调整为${max}。`;
    }
    return true;
  }
  async function refreshScope(manual = false) {
    if (!selectedLessonIds.value.length) {
      sequence++;
      scopeQueued = null;
      scopeController?.abort();
      clearScopeResult();
      lessonCounts.value = {};
      scopeFailed.value = false;
      if (!scopeRunning) loading.value = false;
      return;
    }
    sequence++;
    loading.value = true;
    error.value = "";
    scopeFailed.value = false;
    scopeReady.value = false;
    if (lessonKey() !== confirmedLessonKey) {
      scopeLessons.value = [];
      usableCount.value = 0;
      maxCount.value = 0;
    }
    scopeController?.abort();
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
    scopeController = abort;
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
      const summary = await api.assemblyScope(base, scopeRequestSignal(abort));
      if (ticket !== sequence) return;
      scopeLessons.value = summary.lessons;
      usableCount.value = summary.usableCount;
      maxCount.value = summary.maxCount;
      if (totalCount.value != null && totalCount.value < lockedCount.value) totalCount.value = lockedCount.value;
      if (!totalFilled.value) {
        if (!manual) zeroLessonCounts(summary.lessons);
        confirmedLessonKey = lessonKey(lessonIdsNow);
        scopeReady.value = true;
        scopeFailed.value = false;
        return;
      }
      if (summary.maxCount <= 0) {
        zeroLessonCounts(summary.lessons);
        confirmedLessonKey = lessonKey(lessonIdsNow);
        scopeReady.value = true;
        scopeFailed.value = false;
        return;
      }
      clampTotalToUsable(summary.maxCount);
      const requestedTotal = totalCount.value ?? 0;
      if (requestedTotal > summary.maxCount) {
        confirmedLessonKey = lessonKey(lessonIdsNow);
        scopeReady.value = true;
        scopeFailed.value = false;
        return;
      }
      const result = await api.assemblyScope({
        ...base,
        totalCount: manual ? countSum.value || requestedTotal : requestedTotal,
        ...(counts && countSum.value > 0 ? { lessonCounts: counts } : {}),
      }, scopeRequestSignal(abort));
      if (ticket !== sequence) return;
      scopeLessons.value = result.lessons;
      usableCount.value = result.usableCount;
      maxCount.value = result.maxCount;
      clampTotalToUsable(result.maxCount);
      if (!manual) applyAllocation(result.allocation);
      else if (countSum.value !== totalCount.value) totalCount.value = countSum.value || null;
      confirmedLessonKey = lessonKey(lessonIdsNow);
      scopeReady.value = true;
      scopeFailed.value = false;
    } catch (failure) {
      if (ticket !== sequence || abort.signal.aborted) return;
      if (failure instanceof StaleSessionError) {
        markScopeFailed(failure);
        return;
      }
      markScopeFailed(failure);
    }
  }
  function scheduleScope(manual = false) {
    clearTimers();
    pendingManual = manual;
    loading.value = true;
    scopeReady.value = false;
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
    else if (notice.value.includes("题目数量已调整为")) notice.value = "";
    lessonIds.value = ids;
    scopeReady.value = false;
    scopeFailed.value = false;
    if (lessonKey(ids) !== confirmedLessonKey) {
      scopeLessons.value = [];
      usableCount.value = 0;
      maxCount.value = 0;
    }
    void refreshScope();
  }
  function setTotalCount(value: number | string | null | undefined) {
    const raw = readCount(value);
    if (raw == null || raw <= 0) {
      if (lockedCount.value > 0) {
        totalCount.value = lockedCount.value;
        scheduleScope(false);
        return;
      }
      totalCount.value = null;
      applyingAllocation = true;
      lessonCounts.value = Object.fromEntries(selectedLessonIds.value.map((lessonId) => [lessonId, 0]));
      applyingAllocation = false;
      if (selectedLessonIds.value.length) scheduleScope(true);
      return;
    }
    let next = Math.max(lockedCount.value, Math.min(999, Math.floor(raw)));
    if (scopeReady.value && maxCount.value > 0 && next > maxCount.value && maxCount.value >= lockedCount.value) {
      next = maxCount.value;
      if (!notice.value.startsWith("取消勾选后将去掉")) {
        notice.value = `所选范围只有${maxCount.value}道可用题，题目数量已调整为${maxCount.value}。`;
      }
    }
    if (next === totalCount.value && totalFilled.value) return;
    totalCount.value = next;
    scheduleScope(false);
  }
  function setLessonCount(lessonId: string, value: number | string | null | undefined) {
    const floor = lockedCountFor(lessonId);
    const lesson = scopeLessons.value.find((item) => item.lessonId === lessonId);
    const raw = readCount(value);
    const next = Math.max(floor, Math.min(lesson?.usableCount ?? 0, raw == null || raw < 0 ? 0 : Math.floor(raw)));
    if (next === (lessonCounts.value[lessonId] ?? 0) && countSum.value === (totalCount.value ?? 0)) return;
    lessonCounts.value = { ...lessonCounts.value, [lessonId]: next };
    const sum = Object.values(lessonCounts.value).reduce((total, item) => total + item, 0);
    totalCount.value = sum > 0 ? sum : null;
    scheduleScope(true);
  }
  async function retryScope() {
    if (!selectedLessonIds.value.length) return;
    await refreshScope(pendingManual);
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
    if (loading.value || scopeRunning) {
      error.value = "正在统计可用题目…";
      return;
    }
    if (scopeFailed.value || (selectedLessonIds.value.length && !scopeReady.value)) {
      error.value = SCOPE_FAIL_MESSAGE;
      return;
    }
    const reason = drawBlockReason.value;
    if (reason) {
      error.value = reason;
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
    drawController?.abort();
    const abort = new AbortController();
    drawController = abort;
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
      if (drawController === abort) drawing.value = false;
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
    scopeReady, scopeFailed, selectedLessonIds, countSum, lockedCount, totalFilled, summaryLine, allocationHint, drawBlockReason,
    applyingAllocation: () => applyingAllocation,
    openDrawer, close, loadCatalog, refreshScope, retryScope, setLessonIds, setTotalCount, setLessonCount, startDraw, toggleLock, swap, redraw, backToSettings, resetPreview,
  };
}
