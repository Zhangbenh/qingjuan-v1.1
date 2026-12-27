import { computed, ref, shallowRef, watch } from "vue";
import { LiveApiError, StaleSessionError, liveErrorMessage } from "../http";
import { useKnowledgeApi } from "../knowledge/api";
import type { KnowledgeNode } from "../knowledge/types";
import { validateScoreText } from "../questions/model";
import { useRosterApi } from "../roster/api";
import { useLiveSession } from "../session";
import { usePaperApi } from "./api";
import {
  distributeBucket,
  masteryBucketHint,
  masteryScopePoints,
  masteryWeight,
  reduceCountsForOverlap,
  scaleBuckets,
  shortageNotice,
  suggestedPointCount,
  type MasteryBand,
  type MasteryPointRate,
  type MasteryScope,
} from "./mastery-allocation";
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
  const api = usePaperApi(), knowledge = useKnowledgeApi(), roster = useRosterApi(), session = useLiveSession();
  const open = ref(false), step = ref<"settings" | "preview">("settings");
  const mode = ref<"random" | "mastery">("random");
  const masteryScope = ref<MasteryScope>("grade");
  const masteryClassId = ref<string | null>(null);
  const masteryClasses = shallowRef<{ id: string; name: string; schoolYear: string }[]>([]);
  const masteryByPoint = shallowRef<Record<string, MasteryPointRate>>({});
  const masteryScopeIds = ref<string[]>([]);
  const bucketWanted = ref({ weak: 0, consolidate: 0, untested: 0 });
  const bucketHintMode = ref<{ weak: "suggested" | "allocated"; consolidate: "suggested" | "allocated"; untested: "suggested" | "allocated" }>({ weak: "suggested", consolidate: "suggested", untested: "suggested" });
  const masteryLessonScope = ref<string[]>([]);
  const bucketNotice = ref("");
  const masteryLoading = ref(false);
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
    if (mode.value === "mastery" && paperGrade() == null) return "请先设置试卷年级。";
    if (mode.value === "mastery" && masteryScope.value === "class" && !masteryClassId.value) return "请选择班级。";
    if (mode.value === "mastery" && masteryLoading.value) return "正在读取掌握情况…";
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
    if (mode.value === "mastery") {
      pointIds.value = [];
      wantedTotal.value = 10;
    }
    mode.value = "random";
    masteryScope.value = "grade";
    masteryClassId.value = null;
    masteryByPoint.value = {};
    masteryScopeIds.value = [];
    masteryLessonScope.value = [];
    bucketWanted.value = { weak: 0, consolidate: 0, untested: 0 };
    bucketHintMode.value = { weak: "suggested", consolidate: "suggested", untested: "suggested" };
    bucketNotice.value = "";
    masteryLoading.value = false;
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
      if (mode.value === "mastery") manual = true;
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
  function masteryInfo(pointId: string): MasteryPointRate {
    return masteryByPoint.value[pointId] ?? {
      pointId,
      usableCount: usableCountFor(pointId),
      questionIds: [],
      scoreRate: null,
      testedQuestionCount: 0,
      answerCount: 0,
      band: "untested",
    };
  }
  function usableCountFor(pointId: string) {
    return masteryByPoint.value[pointId]?.usableCount
      ?? scopePoints.value.find((point) => point.pointId === pointId)?.usableCount
      ?? 0;
  }
  function bandOf(pointId: string): MasteryBand {
    return masteryInfo(pointId).band;
  }
  function pointsInBand(band: MasteryBand) {
    const scope = new Set(masteryScopeIds.value);
    return gradePointIds().filter((pointId) => scope.has(pointId) && bandOf(pointId) === band);
  }
  function masteryBands() {
    return Object.fromEntries(gradePointIds().map((pointId) => [pointId, bandOf(pointId)]));
  }
  function masteryUsable() {
    return Object.fromEntries(gradePointIds().map((pointId) => [pointId, masteryInfo(pointId).usableCount]));
  }
  function gradePointIds() {
    return defaultAssemblyPointIds(catalog.value, options.subject(), paperGrade());
  }
  function lessonIdOf(pointId: string) {
    return nodes.value.get(pointId)?.parentId ?? "";
  }
  function gradeLessonIds() {
    return [...new Set(gradePointIds().map((pointId) => lessonIdOf(pointId)).filter(Boolean))];
  }
  function masteryPools() {
    return Object.fromEntries(gradePointIds().map((pointId) => [pointId, masteryInfo(pointId).questionIds ?? []]));
  }
  function overlapDropOrder(left: string, right: string) {
    const rank = { weak: 0, consolidate: 1, untested: 2, strong: 3 };
    const bandDiff = rank[bandOf(right)] - rank[bandOf(left)];
    if (bandDiff) return bandDiff;
    const rateDiff = (masteryInfo(right).scoreRate ?? -1) - (masteryInfo(left).scoreRate ?? -1);
    if (rateDiff) return rateDiff;
    return right.localeCompare(left);
  }
  function applyOverlapReduction() {
    const reduced = reduceCountsForOverlap(pointCounts.value, masteryPools(), overlapDropOrder);
    const changedBands = new Set<"weak" | "consolidate" | "untested">();
    for (const [pointId, count] of Object.entries(reduced)) {
      if (count !== (pointCounts.value[pointId] ?? 0)) {
        const band = bandOf(pointId);
        if (band === "weak" || band === "consolidate" || band === "untested") changedBands.add(band);
      }
    }
    if (!changedBands.size) return;
    pointCounts.value = reduced;
    pointIds.value = masteryScopeIds.value.filter((pointId) => (reduced[pointId] ?? 0) > 0);
    const sum = pointIds.value.reduce((total, pointId) => total + (reduced[pointId] ?? 0), 0);
    wantedTotal.value = sum > 0 ? sum : null;
    totalCount.value = wantedTotal.value;
    syncBucketsFromCounts();
    bucketHintMode.value = {
      ...bucketHintMode.value,
      ...Object.fromEntries([...changedBands].map((band) => [band, "allocated"])),
    };
  }
  function hintPoints(band: "weak" | "consolidate" | "untested") {
    const lessons = new Set(masteryLessonScope.value);
    return gradePointIds()
      .filter((pointId) => bandOf(pointId) === band && lessons.has(lessonIdOf(pointId)))
      .map((pointId) => ({
        usableCount: masteryInfo(pointId).usableCount,
        allocated: masteryScopeIds.value.includes(pointId) ? (pointCounts.value[pointId] ?? 0) : 0,
      }));
  }
  const bucketHints = computed(() => ({
    weak: masteryBucketHint("weak", hintPoints("weak"), bucketHintMode.value.weak),
    consolidate: masteryBucketHint("consolidate", hintPoints("consolidate"), bucketHintMode.value.consolidate),
    untested: masteryBucketHint("untested", hintPoints("untested"), bucketHintMode.value.untested),
  }));
  function syncBucketsFromCounts() {
    const next = { weak: 0, consolidate: 0, untested: 0 };
    const scope = mode.value === "mastery" ? new Set(masteryScopeIds.value) : null;
    for (const [pointId, count] of Object.entries(pointCounts.value)) {
      if (scope && !scope.has(pointId)) continue;
      const band = bandOf(pointId);
      if (band === "weak" || band === "consolidate" || band === "untested") next[band] += count;
    }
    bucketWanted.value = next;
  }
  function bucketPoints(band: MasteryBand) {
    return pointsInBand(band).map((pointId) => ({
      pointId,
      cap: usableCountFor(pointId),
      weight: masteryWeight(band, masteryInfo(pointId).scoreRate),
      floor: lockedCountFor(pointId),
    }));
  }
  function applyBucketCounts(nextWanted: { weak: number; consolidate: number; untested: number }, keepStrong = true, bands: readonly ("weak" | "consolidate" | "untested")[] = ["weak", "consolidate", "untested"]) {
    const notices: string[] = [];
    const nextCounts = { ...pointCounts.value };
    const selected = new Set(pointIds.value);
    for (const band of bands) {
      const points = bucketPoints(band);
      const available = points.reduce((sum, point) => sum + point.cap, 0);
      const requested = Math.max(0, Math.floor(nextWanted[band]));
      const result = distributeBucket(points, requested);
      if (result.shortage) notices.push(shortageNotice(band, requested, available));
      for (const point of points) {
        const count = result.counts[point.pointId] ?? 0;
        nextCounts[point.pointId] = count;
        if (count > 0) selected.add(point.pointId);
        else selected.delete(point.pointId);
      }
    }
    if (!keepStrong) {
      for (const pointId of pointsInBand("strong")) {
        nextCounts[pointId] = 0;
        selected.delete(pointId);
      }
    }
    pointCounts.value = nextCounts;
    pointIds.value = masteryScopeIds.value.filter((pointId) => (nextCounts[pointId] ?? 0) > 0);
    const sum = pointIds.value.reduce((total, pointId) => total + (nextCounts[pointId] ?? 0), 0);
    wantedTotal.value = sum > 0 ? sum : null;
    totalCount.value = wantedTotal.value;
    syncBucketsFromCounts();
    bucketNotice.value = notices.filter(Boolean).join("");
  }
  function applyMasterySuggestion() {
    const nextCounts: Record<string, number> = {};
    const selected: string[] = [];
    for (const pointId of gradePointIds()) {
      const info = masteryInfo(pointId);
      const count = Math.max(lockedCountFor(pointId), suggestedPointCount(info.band, info.usableCount));
      nextCounts[pointId] = info.band === "strong" ? lockedCountFor(pointId) : count;
      if ((nextCounts[pointId] ?? 0) > 0) selected.push(pointId);
    }
    pointCounts.value = nextCounts;
    masteryScopeIds.value = selected;
    masteryLessonScope.value = gradeLessonIds();
    pointIds.value = selected;
    const sum = selected.reduce((total, pointId) => total + (nextCounts[pointId] ?? 0), 0);
    wantedTotal.value = sum > 0 ? sum : null;
    totalCount.value = wantedTotal.value;
    syncBucketsFromCounts();
    bucketHintMode.value = { weak: "suggested", consolidate: "suggested", untested: "suggested" };
    bucketNotice.value = "";
    applyOverlapReduction();
  }
  async function loadMasteryClasses() {
    const grade = paperGrade();
    if (grade == null) {
      masteryClasses.value = [];
      return;
    }
    const scope = session.user?.isAdmin ? "visible" : "teaching";
    const items: { id: string; name: string; schoolYear: string }[] = [];
    let page = 1;
    while (page < 20) {
      const result = await roster.listClasses({ page, pageSize: 100, keyword: "", status: "active", gradeLevel: grade, scope });
      items.push(...result.items.map((item) => ({ id: item.id, name: item.name, schoolYear: item.schoolYear })));
      if (items.length >= result.total || !result.items.length) break;
      page += 1;
    }
    masteryClasses.value = items;
  }
  async function loadMastery(applySuggestion = true) {
    const grade = paperGrade();
    const pointIdsNow = gradePointIds();
    if (grade == null || !pointIdsNow.length) {
      masteryByPoint.value = {};
      return;
    }
    if (masteryScope.value === "class" && !masteryClassId.value) {
      masteryByPoint.value = {};
      return;
    }
    masteryLoading.value = true;
    error.value = "";
    try {
      const result = await api.assemblyMastery({
        subject: options.subject(),
        pointIds: pointIdsNow,
        gradeLevel: grade,
        scope: masteryScope.value,
        ...(masteryScope.value === "class" ? { classId: masteryClassId.value } : {}),
        excludeQuestionIds: options.excludeIds(),
        exceptPaperId: options.paperId() || null,
      });
      masteryByPoint.value = Object.fromEntries(result.points.map((point) => [point.pointId, point]));
      if (applySuggestion) applyMasterySuggestion();
      if (selectedPointIds.value.length) await refreshScope(true);
    } catch (failure) {
      if (!(failure instanceof StaleSessionError)) error.value = assemblyErrorMessage(failure);
    } finally {
      masteryLoading.value = false;
    }
  }
  async function setMode(next: "random" | "mastery") {
    if (next === mode.value) return;
    mode.value = next;
    bucketNotice.value = "";
    error.value = "";
    if (next === "random") {
      masteryByPoint.value = {};
      masteryScopeIds.value = [];
      wantedTotal.value = 10;
      totalCount.value = 10;
      const defaults = defaultAssemblyPointIds(catalog.value, options.subject(), paperGrade());
      pointIds.value = defaults;
      pointCounts.value = {};
      if (defaults.length) await refreshScope(false);
      return;
    }
    masteryScope.value = "grade";
    masteryClassId.value = null;
    await loadMasteryClasses();
    await loadMastery(true);
  }
  async function setMasteryScope(next: MasteryScope) {
    if (mode.value !== "mastery" || next === masteryScope.value) return;
    masteryScope.value = next;
    if (next === "grade") masteryClassId.value = null;
    else if (!masteryClassId.value) masteryClassId.value = masteryClasses.value[0]?.id ?? null;
    await loadMastery(true);
  }
  async function setMasteryClass(classId: string | null) {
    if (mode.value !== "mastery") return;
    masteryClassId.value = classId;
    masteryScope.value = "class";
    await loadMastery(true);
  }
  function setBucketCount(band: "weak" | "consolidate" | "untested", value: number | string | null | undefined) {
    if (mode.value !== "mastery") return;
    const raw = readCount(value);
    const next = { ...bucketWanted.value, [band]: raw == null || raw < 0 ? 0 : Math.min(999, Math.floor(raw)) };
    bucketHintMode.value = { ...bucketHintMode.value, [band]: "allocated" };
    applyBucketCounts(next, true, [band]);
    if (selectedPointIds.value.length) scheduleScope(true);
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
    if (mode.value === "mastery") {
      masteryScopeIds.value = ids;
      const keptLessons = new Set(ids.map((pointId) => lessonIdOf(pointId)));
      masteryLessonScope.value = masteryLessonScope.value.filter((lessonId) => keptLessons.has(lessonId) || !gradePointIds().some((pointId) => lessonIdOf(pointId) === lessonId && masteryInfo(pointId).usableCount > 0));
      for (const lessonId of keptLessons) if (lessonId && !masteryLessonScope.value.includes(lessonId)) masteryLessonScope.value = [...masteryLessonScope.value, lessonId];
    }
    pointIds.value = ids;
    pendingManual = mode.value === "mastery";
    scopeFailed.value = false;
    if (!ids.length) {
      scopeReady.value = false;
      clearScopeResult();
      pointCounts.value = {};
      if (mode.value === "mastery") syncBucketsFromCounts();
    } else {
      scopeReady.value = false;
      retainSelectedPoints(ids);
      if (mode.value === "mastery") {
        const nextCounts = { ...pointCounts.value };
        for (const pointId of ids) {
          if (nextCounts[pointId] == null) {
            const info = masteryInfo(pointId);
            nextCounts[pointId] = info.band === "strong"
              ? (info.usableCount > 0 ? 1 : 0)
              : suggestedPointCount(info.band, info.usableCount);
          }
        }
        pointCounts.value = nextCounts;
        pointIds.value = ids.filter((pointId) => (nextCounts[pointId] ?? 0) > 0);
        syncBucketsFromCounts();
        const sum = pointIds.value.reduce((total, pointId) => total + (nextCounts[pointId] ?? 0), 0);
        wantedTotal.value = sum > 0 ? sum : null;
        totalCount.value = wantedTotal.value;
      }
    }
    void refreshScope(mode.value === "mastery");
  }
  function setTotalCount(value: number | string | null | undefined) {
    if (mode.value === "mastery") {
      const raw = readCount(value);
      const strong = Object.entries(pointCounts.value).reduce((sum, [pointId, count]) => sum + (bandOf(pointId) === "strong" ? count : 0), 0);
      if (raw == null || raw <= 0) {
        applyBucketCounts({ weak: 0, consolidate: 0, untested: 0 }, true);
        if (selectedPointIds.value.length) scheduleScope(true);
        return;
      }
      let next = Math.min(999, Math.floor(raw));
      if (next < lockedCount.value) {
        next = lockedCount.value;
        notice.value = lockedFloorNotice();
      } else clearLockedFloorNotice();
      const scaled = scaleBuckets(bucketWanted.value, Math.max(0, next - strong));
      bucketHintMode.value = { weak: "allocated", consolidate: "allocated", untested: "allocated" };
      applyBucketCounts(scaled, true);
      if ((totalCount.value ?? 0) !== next && !bucketNotice.value) {
        bucketNotice.value = `题目数量已按三部分现有题量调整为${totalCount.value ?? 0}。`;
      }
      if (selectedPointIds.value.length) scheduleScope(true);
      return;
    }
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
    const current = mode.value === "mastery" ? masteryScopeIds.value : pointIds.value;
    if (!current.includes(pointId)) setPointIds([...current, pointId]);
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
    if (mode.value === "mastery") {
      syncBucketsFromCounts();
      const band = bandOf(pointId);
      if (band === "weak" || band === "consolidate" || band === "untested") bucketHintMode.value = { ...bucketHintMode.value, [band]: "allocated" };
      bucketNotice.value = "";
    }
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
    mode, masteryScope, masteryClassId, masteryClasses, masteryByPoint, masteryScopeIds, bucketWanted, bucketHints, bucketNotice, masteryLoading,
    applyingAllocation: () => applyingAllocation,
    openDrawer, close, loadCatalog, refreshScope, retryScope, readPointUsable, includePoint, setPointIds, setTotalCount, setPointCount, startDraw, toggleLock, swap, redraw, backToSettings, showPreview, resetPreview,
    setMode, setMasteryScope, setMasteryClass, setBucketCount, masteryInfo, masteryBands, masteryUsable,
  };
}
