import { computed, ref, shallowRef, watch } from "vue";
import { LiveApiError, StaleSessionError, liveErrorMessage } from "../http";
import { useKnowledgeApi } from "../knowledge/api";
import type { KnowledgeNode } from "../knowledge/types";
import { validateScoreText } from "../questions/model";
import { usePaperApi } from "./api";
import { allocationNotice, catalogMap, defaultAssemblyPointIds, scopeSummary } from "./scope-selection";
import type { AutoAssemblyDrawItem, AutoAssemblyPoint, PointCount } from "./types";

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
  const pointIds = ref<string[]>([]);
  const wantedTotal = ref<number | null>(10);
  const totalCount = ref<number | null>(10), scoreEach = ref("2");
  const scopePoints = shallowRef<AutoAssemblyPoint[]>([]), usableCount = ref(0), maxCount = ref(0);
  const pointCounts = ref<Record<string, number>>({});
  const drawn = shallowRef<AutoAssemblyDrawItem[]>([]);
  const locked = ref(new Set<string>());
  const loading = ref(false), drawing = ref(false), error = ref(""), catalogError = ref(""), notice = ref("");
  const scopeReady = ref(false), scopeFailed = ref(false);
  const drawSnapshot = ref<{ pointIds: string[]; totalCount: number | null; pointCounts: Record<string, number> } | null>(null);
  let sequence = 0, scopeController: AbortController | undefined, drawController: AbortController | undefined;
  let countTimer: ReturnType<typeof setTimeout> | undefined;
  let pendingManual = false;
  let applyingAllocation = false;
  let scopeRunning = false;
  let scopeQueued: boolean | null = null;
  let scopeTask: Promise<void> | null = null;
  let confirmedPointKey = "";

  const selectedPointIds = computed(() => pointIds.value);
  const countSum = computed(() => Object.values(pointCounts.value).reduce((sum, value) => sum + value, 0));
  const lockedRows = computed(() => drawn.value.filter((row) => locked.value.has(row.questionId)));
  const lockedCount = computed(() => lockedRows.value.length);
  const nodes = computed(() => catalogMap(catalog.value));
  const paperGrade = () => {
    const grade = options.gradeLevel();
    return typeof grade === "number" ? grade : null;
  };
  function inPaperGrade(book: KnowledgeNode) {
    const grade = paperGrade();
    return grade == null || book.gradeLevel === grade;
  }
  function pointInPaperGrade(pointId: string) {
    const point = nodes.value.get(pointId);
    const lesson = point?.parentId ? nodes.value.get(point.parentId) : undefined;
    const unit = lesson?.parentId ? nodes.value.get(lesson.parentId) : undefined;
    const book = unit?.parentId ? nodes.value.get(unit.parentId) : undefined;
    return !!book && book.nodeType === "book" && inPaperGrade(book);
  }
  function applyPaperGrade() {
    books.value = catalog.value.filter((node) => node.nodeType === "book" && node.subject === options.subject() && inPaperGrade(node));
    const kept = pointIds.value.filter((pointId) => pointInPaperGrade(pointId));
    if (kept.length === pointIds.value.length) return;
    if (drawn.value.some((row) => !kept.includes(row.pointId))) resetPreview();
    setPointIds(kept);
  }
  const totalFilled = computed(() => totalCount.value != null && totalCount.value >= 1);
  const wantedFilled = computed(() => wantedTotal.value != null && wantedTotal.value >= 1);
  const hasDisplayedScope = computed(() => selectedPointIds.value.length > 0 && scopePoints.value.length > 0 && !scopeFailed.value);
  const summaryLine = computed(() => hasDisplayedScope.value ? scopeSummary(selectedPointIds.value, nodes.value, usableCount.value) : "");
  const allocationHint = computed(() => hasDisplayedScope.value ? allocationNotice(scopePoints.value, pointCounts.value, totalCount.value) : "");
  const clampHint = computed(() => {
    if (!hasDisplayedScope.value || !wantedFilled.value || maxCount.value <= 0) return "";
    if ((wantedTotal.value ?? 0) > maxCount.value && maxCount.value >= lockedCount.value && totalCount.value === maxCount.value) {
      return `所选范围只有${maxCount.value}道可用题，题目数量已调整为${maxCount.value}。`;
    }
    return "";
  });
  const drawBlockReason = computed(() => {
    if (drawing.value) return "";
    if (!hasDisplayedScope.value && (loading.value || (selectedPointIds.value.length && !scopeReady.value && !scopeFailed.value))) return "正在统计可用题目…";
    if (scopeFailed.value) return SCOPE_FAIL_MESSAGE;
    if (!selectedPointIds.value.length) return "请先勾选出题范围。";
    if (!totalFilled.value) return "请填写题目数量";
    if (maxCount.value <= 0) return "所选范围暂无可用题。";
    if (lockedCount.value > maxCount.value) return `已锁定${lockedCount.value}道题，但所选范围只有${maxCount.value}道可用题。`;
    if ((totalCount.value ?? 0) > maxCount.value) return `所选范围只有${maxCount.value}道可用题，请把题目数量调整到不超过${maxCount.value}。`;
    if (countSum.value !== totalCount.value && !(loading.value && hasDisplayedScope.value)) return "各知识点题数之和须等于本次抽题总数。";
    const scoreError = validateScoreText(scoreEach.value).replace("默认分值", "每题分值");
    if (scoreError) return scoreError;
    return "";
  });

  function pointKey(ids = selectedPointIds.value) {
    return ids.join();
  }
  function lockedPayload() {
    return lockedRows.value.map((row) => ({ questionId: row.questionId, pointId: row.pointId }));
  }
  function lockedCountFor(pointId: string) {
    return lockedRows.value.filter((row) => row.pointId === pointId).length;
  }
  function droppedLocks(nextPointIds: string[]) {
    const allowed = new Set(nextPointIds);
    return lockedRows.value.filter((row) => !allowed.has(row.pointId));
  }
  function clearTimers() {
    if (countTimer) { clearTimeout(countTimer); countTimer = undefined; }
  }
  function resetPreview() {
    drawn.value = [];
    locked.value = new Set();
    drawSnapshot.value = null;
    step.value = "settings";
  }
  function captureDrawSnapshot() {
    drawSnapshot.value = {
      pointIds: selectedPointIds.value.slice(),
      totalCount: totalCount.value,
      pointCounts: { ...pointCounts.value },
    };
  }
  function sameDrawSettings() {
    const snapshot = drawSnapshot.value;
    if (!snapshot || snapshot.totalCount !== totalCount.value) return false;
    if (snapshot.pointIds.length !== selectedPointIds.value.length) return false;
    if (snapshot.pointIds.some((pointId, index) => pointId !== selectedPointIds.value[index])) return false;
    const pointIdsNow = new Set([...snapshot.pointIds, ...Object.keys(snapshot.pointCounts), ...Object.keys(pointCounts.value)]);
    for (const pointId of pointIdsNow) {
      if ((snapshot.pointCounts[pointId] ?? 0) !== (pointCounts.value[pointId] ?? 0)) return false;
    }
    return true;
  }
  const canReturnToPreview = computed(() => drawn.value.length > 0 && !drawing.value && sameDrawSettings());
  function clearScopeResult() {
    scopeReady.value = false;
    scopePoints.value = [];
    usableCount.value = 0;
    maxCount.value = 0;
    confirmedPointKey = "";
  }
  function markScopeFailed(failure: unknown) {
    scopeFailed.value = true;
    scopeReady.value = false;
    error.value = scopeFailureMessage(failure);
    scopePoints.value = [];
    usableCount.value = 0;
    maxCount.value = 0;
  }
  function retainSelectedPoints(ids: string[]) {
    const allowed = new Set(ids);
    const kept = scopePoints.value.filter((point) => allowed.has(point.pointId));
    if (kept.length !== scopePoints.value.length) scopePoints.value = kept;
    const nextCounts = { ...pointCounts.value };
    let changed = false;
    for (const pointId of Object.keys(nextCounts)) {
      if (!allowed.has(pointId)) {
        delete nextCounts[pointId];
        changed = true;
      }
    }
    if (changed) pointCounts.value = nextCounts;
  }
  function close() {
    sequence++;
    scopeQueued = null;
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
    totalCount.value = wantedTotal.value;
    pointCounts.value = {};
  }
  async function loadCatalog() {
    catalogError.value = "";
    try {
      const result = await knowledge.list();
      catalog.value = result.items;
      applyPaperGrade();
    } catch (failure) {
      if (!(failure instanceof StaleSessionError)) catalogError.value = liveErrorMessage(failure);
    }
  }
  async function openDrawer() {
    open.value = true;
    error.value = "";
    notice.value = "";
    totalCount.value = wantedTotal.value;
    if (!catalog.value.length) await loadCatalog();
    if (!open.value) return;
    applyPaperGrade();
    if (!selectedPointIds.value.length) {
      const defaults = defaultAssemblyPointIds(catalog.value, options.subject(), paperGrade());
      if (defaults.length) {
        setPointIds(defaults);
        await refreshScope();
        return;
      }
    }
    if (selectedPointIds.value.length) await refreshScope();
    else {
      loading.value = false;
      clearScopeResult();
      pointCounts.value = {};
    }
  }
  function applyAllocation(allocation: PointCount[] | null | undefined) {
    if (!allocation) return;
    applyingAllocation = true;
    pointCounts.value = Object.fromEntries(allocation.map((item) => [item.pointId, item.count]));
    const sum = allocation.reduce((total, item) => total + item.count, 0);
    if (totalFilled.value) totalCount.value = sum;
    applyingAllocation = false;
  }
  function zeroPointCounts(points: AutoAssemblyPoint[]) {
    applyingAllocation = true;
    pointCounts.value = Object.fromEntries(points.map((item) => [item.pointId, lockedCountFor(item.pointId)]));
    applyingAllocation = false;
  }
  function lockedFloorNotice() {
    return `已锁定${lockedCount.value}道题，题目数量不能少于${lockedCount.value}。`;
  }
  function clearLockedFloorNotice() {
    if (notice.value.includes("题目数量不能少于")) notice.value = "";
  }
  function syncEffectiveTotal(max: number, ready: boolean) {
    if (!wantedFilled.value) {
      totalCount.value = lockedCount.value > 0 ? lockedCount.value : null;
      return;
    }
    let next = wantedTotal.value ?? 0;
    if (ready && max > 0 && next > max && max >= lockedCount.value) next = max;
    if (next < lockedCount.value) next = lockedCount.value;
    totalCount.value = next;
  }
  async function refreshScope(manual = false) {
    if (!selectedPointIds.value.length) {
      sequence++;
      scopeQueued = null;
      scopeController?.abort();
      clearScopeResult();
      pointCounts.value = {};
      scopeFailed.value = false;
      totalCount.value = wantedTotal.value;
      if (!scopeRunning) loading.value = false;
      return;
    }
    sequence++;
    loading.value = true;
    error.value = "";
    scopeFailed.value = false;
    scopeReady.value = false;
    retainSelectedPoints(selectedPointIds.value);
    scopeController?.abort();
    if (scopeRunning) {
      scopeQueued = manual;
      if (scopeTask) await scopeTask;
      return;
    }
    scopeTask = drainScope(manual).finally(() => { scopeTask = null; });
    await scopeTask;
  }
  async function drainScope(manual: boolean) {
    scopeRunning = true;
    try {
      let nextManual = manual;
      while (open.value && selectedPointIds.value.length) {
        const ticket = sequence;
        scopeQueued = null;
        await runScopeOnce(nextManual, ticket);
        if (scopeQueued === null) break;
        nextManual = scopeQueued;
      }
    } finally {
      scopeRunning = false;
      if (scopeQueued !== null && open.value && selectedPointIds.value.length) {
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
      const pointIdsNow = selectedPointIds.value.slice();
      const counts = manual
        ? pointIdsNow.map((pointId) => ({ pointId, count: pointCounts.value[pointId] ?? 0 }))
        : undefined;
      const base = {
        subject: options.subject(),
        pointIds: pointIdsNow,
        excludeQuestionIds: options.excludeIds(),
        exceptPaperId: options.paperId() || null,
        lockedQuestions: lockedPayload(),
        ...(paperGrade() ? { gradeLevel: paperGrade() } : {}),
      };
      const summary = await api.assemblyScope(base, scopeRequestSignal(abort));
      if (ticket !== sequence) return;
      scopePoints.value = summary.points;
      usableCount.value = summary.usableCount;
      maxCount.value = summary.maxCount;
      if (!wantedFilled.value) {
        totalCount.value = lockedCount.value > 0 ? lockedCount.value : null;
        if (!manual) zeroPointCounts(summary.points);
        confirmedPointKey = pointKey(pointIdsNow);
        scopeReady.value = true;
        scopeFailed.value = false;
        return;
      }
      if (summary.maxCount <= 0) {
        syncEffectiveTotal(summary.maxCount, true);
        zeroPointCounts(summary.points);
        confirmedPointKey = pointKey(pointIdsNow);
        scopeReady.value = true;
        scopeFailed.value = false;
        return;
      }
      syncEffectiveTotal(summary.maxCount, true);
      const requestedTotal = totalCount.value ?? 0;
      if (requestedTotal > summary.maxCount) {
        confirmedPointKey = pointKey(pointIdsNow);
        scopeReady.value = true;
        scopeFailed.value = false;
        return;
      }
      const result = await api.assemblyScope({
        ...base,
        totalCount: manual ? countSum.value || requestedTotal : requestedTotal,
        ...(counts && countSum.value > 0 ? { pointCounts: counts } : {}),
      }, scopeRequestSignal(abort));
      if (ticket !== sequence) return;
      scopePoints.value = result.points;
      usableCount.value = result.usableCount;
      maxCount.value = result.maxCount;
      syncEffectiveTotal(result.maxCount, true);
      if (!manual) applyAllocation(result.allocation);
      else if (countSum.value !== totalCount.value) totalCount.value = countSum.value || null;
      confirmedPointKey = pointKey(pointIdsNow);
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
  async function readPointUsable(ids: string[]) {
    if (!ids.length) return {} as Record<string, number>;
    const summary = await api.assemblyScope({
      subject: options.subject(),
      pointIds: ids,
      excludeQuestionIds: options.excludeIds(),
      exceptPaperId: options.paperId() || null,
      ...(paperGrade() ? { gradeLevel: paperGrade() } : {}),
    });
    return Object.fromEntries(summary.points.map((point) => [point.pointId, point.usableCount]));
  }
  function setPointIds(ids: string[]) {
    const dropped = droppedLocks(ids);
    if (dropped.length) {
      notice.value = `取消勾选后将去掉已锁定的题目：${dropped.map((row) => row.stemPreview || "图片题干").join("、")}`;
      const nextLocked = new Set(locked.value);
      for (const row of dropped) nextLocked.delete(row.questionId);
      locked.value = nextLocked;
      drawn.value = drawn.value.filter((row) => !dropped.some((item) => item.questionId === row.questionId));
    } else if (notice.value.startsWith("取消勾选后将去掉")) notice.value = "";
    else clearLockedFloorNotice();
    pointIds.value = ids;
    pendingManual = false;
    scopeFailed.value = false;
    if (!ids.length) {
      scopeReady.value = false;
      clearScopeResult();
      pointCounts.value = {};
    } else {
      scopeReady.value = false;
      retainSelectedPoints(ids);
    }
    void refreshScope();
  }
  function setTotalCount(value: number | string | null | undefined) {
    const raw = readCount(value);
    if (raw == null || raw <= 0) {
      if (lockedCount.value > 0) {
        wantedTotal.value = lockedCount.value;
        totalCount.value = lockedCount.value;
        notice.value = lockedFloorNotice();
        scheduleScope(false);
        return;
      }
      wantedTotal.value = null;
      totalCount.value = null;
      applyingAllocation = true;
      pointCounts.value = Object.fromEntries(selectedPointIds.value.map((pointId) => [pointId, 0]));
      applyingAllocation = false;
      if (selectedPointIds.value.length) scheduleScope(true);
      return;
    }
    let next = Math.min(999, Math.floor(raw));
    if (next < lockedCount.value) {
      next = lockedCount.value;
      notice.value = lockedFloorNotice();
    } else clearLockedFloorNotice();
    wantedTotal.value = next;
    syncEffectiveTotal(maxCount.value, scopeReady.value);
    scheduleScope(false);
  }
  async function includePoint(pointId: string) {
    if (!pointIds.value.includes(pointId)) setPointIds([...pointIds.value, pointId]);
    if (pointIds.value.length) await refreshScope();
  }
  function setPointCount(pointId: string, value: number | string | null | undefined) {
    const floor = lockedCountFor(pointId);
    const point = scopePoints.value.find((item) => item.pointId === pointId);
    const raw = readCount(value);
    const next = Math.max(floor, Math.min(point?.usableCount ?? 0, raw == null || raw < 0 ? 0 : Math.floor(raw)));
    if (next === (pointCounts.value[pointId] ?? 0) && countSum.value === (totalCount.value ?? 0)) return;
    pointCounts.value = { ...pointCounts.value, [pointId]: next };
    const sum = Object.values(pointCounts.value).reduce((total, item) => total + item, 0);
    wantedTotal.value = sum > 0 ? sum : null;
    totalCount.value = wantedTotal.value;
    clearLockedFloorNotice();
    scheduleScope(true);
  }
  async function retryScope() {
    if (!selectedPointIds.value.length) return;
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
    if (scopeFailed.value || (selectedPointIds.value.length && !scopeReady.value)) {
      error.value = SCOPE_FAIL_MESSAGE;
      return;
    }
    const reason = drawBlockReason.value;
    if (reason) {
      error.value = reason;
      return;
    }
    await runDraw({
      pointCounts: selectedPointIds.value.map((pointId) => ({ pointId, count: pointCounts.value[pointId] ?? 0 })),
      lockedQuestions: lockedPayload(),
    });
    if (!error.value) {
      captureDrawSnapshot();
      step.value = "preview";
    }
  }
  function byTextbook(items: AutoAssemblyDrawItem[]) {
    const rank = new Map(scopePoints.value.map((point, index) => [point.pointId, index]));
    return items
      .map((item, index) => ({ item, index }))
      .sort((left, right) => (rank.get(left.item.pointId) ?? Number.MAX_SAFE_INTEGER) - (rank.get(right.item.pointId) ?? Number.MAX_SAFE_INTEGER) || left.index - right.index)
      .map((entry) => entry.item);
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
        else ordered.push(row);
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
  async function runDraw(extra: { pointCounts: PointCount[]; lockedQuestions?: { questionId: string; pointId: string }[]; keepQuestions?: { questionId: string; pointId: string }[]; replaceQuestionId?: string; replacePointId?: string }) {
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
        ...(paperGrade() ? { gradeLevel: paperGrade() } : {}),
        ...extra,
      }, abort.signal);
      if (ticket !== sequence) return;
      drawn.value = byTextbook(previous.length ? keepPreviewOrder(previous, result.items, extra.replaceQuestionId) : result.items);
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
  function swapBlockedMessage(item: AutoAssemblyDrawItem) {
    return `${item.pointName}没有其他可用题了，这道题保持不变。`;
  }
  function noAlternative(failure: unknown) {
    return failure instanceof LiveApiError && !!failure.fieldErrors?.some((item) => item.code === "no_alternative" || item.message.includes("没有别的题目可以替换"));
  }
  async function swap(item: AutoAssemblyDrawItem) {
    const before = drawn.value.slice();
    const keep = drawn.value.filter((row) => row.questionId !== item.questionId && !locked.value.has(row.questionId)).map((row) => ({ questionId: row.questionId, pointId: row.pointId }));
    drawController?.abort();
    const abort = new AbortController();
    drawController = abort;
    const ticket = ++sequence;
    drawing.value = true;
    loading.value = false;
    error.value = "";
    try {
      const result = await api.assemblyDraw({
        subject: options.subject(),
        excludeQuestionIds: options.excludeIds(),
        exceptPaperId: options.paperId() || null,
        pointCounts: selectedPointIds.value.map((pointId) => ({ pointId, count: pointCounts.value[pointId] ?? 0 })),
        lockedQuestions: lockedPayload(),
        keepQuestions: keep,
        replaceQuestionId: item.questionId,
        replacePointId: item.pointId,
      }, abort.signal);
      if (ticket !== sequence) return;
      const replaced = result.items.some((row) => !before.some((old) => old.questionId === row.questionId));
      if (!replaced) {
        drawn.value = before;
        error.value = swapBlockedMessage(item);
        return;
      }
      drawn.value = keepPreviewOrder(before, result.items, item.questionId);
    } catch (failure) {
      if (ticket !== sequence || abort.signal.aborted || failure instanceof StaleSessionError) return;
      drawn.value = before;
      error.value = noAlternative(failure) ? swapBlockedMessage(item) : assemblyErrorMessage(failure);
    } finally {
      if (drawController === abort) drawing.value = false;
    }
  }
  async function redraw() {
    await runDraw({
      pointCounts: selectedPointIds.value.map((pointId) => ({ pointId, count: pointCounts.value[pointId] ?? 0 })),
      lockedQuestions: lockedPayload(),
    });
  }
  function backToSettings() {
    step.value = "settings";
    error.value = "";
  }
  function showPreview() {
    if (step.value !== "settings" || drawing.value || !canReturnToPreview.value) return;
    step.value = "preview";
    error.value = "";
  }
  watch(() => options.gradeLevel(), (value, previous) => {
    if (value === previous || !catalog.value.length) return;
    applyPaperGrade();
  });

  return {
    open, step, catalog, books, pointIds, wantedTotal, totalCount, scoreEach,
    scopePoints, usableCount, maxCount, pointCounts, drawn, locked, loading, drawing, error, catalogError, notice,
    scopeReady, scopeFailed, hasDisplayedScope, selectedPointIds, countSum, lockedCount, totalFilled, summaryLine, allocationHint, clampHint, drawBlockReason, canReturnToPreview,
    applyingAllocation: () => applyingAllocation,
    openDrawer, close, loadCatalog, refreshScope, retryScope, readPointUsable, includePoint, setPointIds, setTotalCount, setPointCount, startDraw, toggleLock, swap, redraw, backToSettings, showPreview, resetPreview,
  };
}
