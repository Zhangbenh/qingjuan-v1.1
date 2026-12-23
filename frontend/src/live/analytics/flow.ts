import { computed, onScopeDispose, ref, shallowReactive, shallowRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useLiveSession } from "../session";
import { liveErrorMessage, StaleSessionError } from "../http";
import { useTaskContext } from "../tasks/detail-flow";
import type { TaskDetail } from "../tasks/types";
import { usePaperApi } from "../papers/api";
import { assertPaperDetail } from "../papers/model";
import type { PaperDetail } from "../papers/types";
import { useGradingApi } from "../grading/api";
import { assertTeacherAnswer } from "../grading/model";
import type { TeacherAnswer } from "../grading/types";
import { useAnalyticsApi } from "./api";
import { analysisLocation, analysisQuery } from "./location";
import { assertAnalysis, assertResults, invalidAnalysis } from "./model";
import type { AnalysisLocation, QuestionAnalysis, ResultCell, ResultRow, StudentResultSort, StudentResultsFilters, TaskAnalysis, TaskResultsPage } from "./types";

const detailPageSize = 50;
const refreshInterval = 15_000;

export function useAnalytics() {
  const route = useRoute(), router = useRouter(), session = useLiveSession(), { task } = useTaskContext(), api = useAnalyticsApi(), grading = useGradingApi(), papers = usePaperApi();
  const location = computed(() => analysisLocation(route.query));
  const answer = shallowRef<(TeacherAnswer & { explanation?: string }) | null>(null), paper = shallowRef<PaperDetail | null>(null);
  const answerLoading = ref(false), answerError = ref(""), paperLoading = ref(false), paperError = ref("");
  let answerSequence = 0, paperSequence = 0, answerController: AbortController | undefined, paperController: AbortController | undefined;
  const overviewKey = computed(() => JSON.stringify([task.value?.taskId, location.value.classId]));
  const sessionState = [() => session.scopeEpoch, () => session.checking, () => session.error] as const;
  const scoreOrder = computed(() => location.value.scoreSort ?? "number");
  const detailOrder = computed(() => location.value.detailSort ?? "number");

  function scopedRead<T>(key: () => string, read: (current: TaskDetail, filters: AnalysisLocation, signal: AbortSignal) => Promise<T>) {
    const data = shallowRef<T | null>(null);
    const loading = ref(false);
    const error = ref("");
    let controller: AbortController | undefined;
    let loadedKey = "";
    let requestKey = "";

    async function load(background = false) {
      const current = task.value, filters = location.value;
      if (!current || !session.user || session.checking || session.error) return;
      const requestedKey = key(), owner = session.workspaceEpoch, epoch = session.scopeEpoch;
      const requestScope = JSON.stringify([requestedKey, owner, epoch]);
      if (controller && requestScope === requestKey) return;
      if (requestedKey !== loadedKey) {
        data.value = null;
        error.value = "";
      }
      controller?.abort();
      const abort = new AbortController();
      controller = abort;
      requestKey = requestScope;
      loading.value = true;
      const currentRequest = () => controller === abort && requestedKey === key()
        && owner === session.workspaceEpoch && epoch === session.scopeEpoch && !session.checking;
      try {
        const value = await read(current, filters, abort.signal);
        if (!currentRequest()) return;
        loadedKey = requestedKey;
        data.value = value;
        error.value = "";
      } catch (failure) {
        if (currentRequest() && !(failure instanceof StaleSessionError) && (!background || !data.value))
          error.value = liveErrorMessage(failure);
      } finally {
        if (controller === abort) {
          controller = undefined;
          loading.value = false;
        }
      }
    }

    function clear() {
      controller?.abort();
      controller = undefined;
      loadedKey = "";
      data.value = null;
      loading.value = false;
      error.value = "";
    }
    return { data, loading, error, load, clear };
  }

  const overviewRead = scopedRead<TaskAnalysis>(() => overviewKey.value, async (current, filters, signal) => {
    const data = await api.analysis(current.taskId, filters, signal);
    assertAnalysis(data, current, filters);
    return data;
  });
  function resultStream(pageSize: () => number, sort: () => StudentResultSort, anchor: () => number) {
    const key = computed(() => JSON.stringify([overviewKey.value, pageSize(), sort()]));
    const pages = shallowRef(new Map<number, TaskResultsPage>());
    const displayedKey = ref("");
    const refreshing = shallowRef<AbortController>();
    const refreshError = ref("");
    const requests = shallowReactive(new Map<number, AbortController>());
    const errors = shallowReactive(new Map<number, string>());
    const lastPage = computed(() => {
      const classId = location.value.classId;
      const groups = task.value?.classes ?? [];
      const total = groups.filter(group => !classId || group.classId === classId)
        .reduce((sum, group) => sum + group.expected, 0);
      return Math.max(1, Math.ceil(total / pageSize()));
    });
    const nextPage = computed(() => {
      let page = 1;
      while (pages.value.has(page)) page++;
      return page;
    });
    const data = computed(() => {
      const first = pages.value.get(1);
      if (!first) return null;
      const rows = new Map<string, ResultRow>();
      for (let page = 1; page < nextPage.value; page++) {
        for (const row of pages.value.get(page)!.items) {
          if (!rows.has(row.taskStudentId)) rows.set(row.taskStudentId, row);
        }
      }
      return { ...first, items: Array.from(rows.values()) };
    });
    const currentOrder = computed(() => displayedKey.value === key.value);
    const hasMore = computed(() => currentOrder.value && !refreshing.value && nextPage.value <= lastPage.value);
    const loading = computed(() => !!refreshing.value || requests.has(nextPage.value));
    const moreError = computed(() => data.value ? errors.get(nextPage.value) ?? "" : "");
    const pageAt = (page: number) => currentOrder.value ? pages.value.get(page) : undefined;

    function beginRead() {
      const current = task.value, scope = key.value, owner = session.workspaceEpoch, epoch = session.scopeEpoch;
      if (!current || !session.user || session.checking || session.error) return;
      const filters = { classId: location.value.classId, pageSize: pageSize(), sort: sort() };
      const abort = new AbortController();
      return {
        abort, scope,
        valid: () => !abort.signal.aborted && scope === key.value
          && owner === session.workspaceEpoch && epoch === session.scopeEpoch && !session.checking,
        async fetch(page: number) {
          const query: StudentResultsFilters = { ...filters, page };
          const result = await api.results(current.taskId, query, abort.signal);
          assertResults(result, current, query);
          return result;
        },
      };
    }

    async function readPage(page: number, retry = false) {
      if (refreshing.value || !currentOrder.value || page > lastPage.value
        || requests.has(page) || (!retry && pages.value.has(page))) return;
      const request = beginRead();
      if (!request) return;
      const { abort } = request;
      requests.set(page, abort);
      errors.delete(page);
      try {
        const packet = await request.fetch(page);
        if (request.valid()) pages.value = new Map(pages.value).set(page, packet);
      } catch (failure) {
        if (request.valid() && !(failure instanceof StaleSessionError)) errors.set(page, liveErrorMessage(failure));
      } finally {
        if (requests.get(page) === abort) requests.delete(page);
      }
    }

    function cancel() {
      refreshing.value?.abort();
      refreshing.value = undefined;
      for (const request of requests.values()) request.abort();
      requests.clear();
    }

    function clear() {
      cancel();
      displayedKey.value = "";
      pages.value = new Map();
      errors.clear();
      refreshError.value = "";
    }

    async function refresh(background = false) {
      if (refreshing.value || (background && requests.size)) return;
      const request = beginRead();
      if (!request) return;
      const targets = Array.from(new Set([1, ...pages.value.keys(), ...requests.keys(), anchor()]))
        .filter(page => page <= lastPage.value).sort((a, b) => a - b);
      cancel();
      refreshing.value = request.abort;
      const updated = new Map<number, TaskResultsPage>();
      const students = new Set<string>();
      try {
        for (const page of targets) {
          const packet = await request.fetch(page);
          if (!request.valid()) return;
          // A grade can move a student across pages between reads.
          for (const row of packet.items) {
            if (students.has(row.taskStudentId)) invalidAnalysis();
            students.add(row.taskStudentId);
          }
          updated.set(page, packet);
        }
        displayedKey.value = request.scope;
        pages.value = updated;
        errors.clear();
        refreshError.value = "";
      } catch (failure) {
        if (request.valid() && !(failure instanceof StaleSessionError) && (!background || !data.value))
          refreshError.value = liveErrorMessage(failure);
      } finally {
        if (refreshing.value === request.abort) refreshing.value = undefined;
      }
    }

    function pageFor(row: ResultRow) {
      if (!currentOrder.value) return;
      for (const [page, packet] of pages.value) if (packet.items.some(item => item.taskStudentId === row.taskStudentId)) return page;
    }

    watch(overviewKey, clear, { flush: "sync" });
    watch(key, () => { cancel(); errors.clear(); refreshError.value = ""; }, { flush: "sync" });
    watch(() => session.scopeEpoch, cancel, { flush: "sync" });
    watch([key, ...sessionState], () => void refresh(), { immediate: true });
    watch([anchor, refreshing], ([page, batch]) => {
      if (page > 1 && !batch && !refreshError.value && !errors.has(page)) void readPage(page);
    });
    watch([anchor, nextPage, refreshing], ([page, next]) => {
      if (page <= lastPage.value && next > 1 && next < page && !refreshError.value && !errors.has(next)) void readPage(next);
    });

    return {
      data, currentOrder, hasMore, loading, moreError, refreshError, clear, readPage, refresh, pageFor, pageAt,
      loadedPages: computed(() => pages.value.has(1) ? nextPage.value - 1 : 0),
      loadingMore: computed(() => requests.has(nextPage.value)),
      pageLoading: (page: number) => requests.has(page) || !!refreshing.value && !pageAt(page),
      pageError: (page: number) => errors.get(page) ?? (pageAt(page) ? "" : refreshError.value),
      loadMore: () => refreshError.value ? refresh() : readPage(nextPage.value, !!moreError.value),
    };
  }

  const detailPosition = computed(() => location.value.detailPage);
  const scores = resultStream(() => location.value.pageSize, () => scoreOrder.value, () => location.value.page);
  const details = resultStream(() => detailPageSize, () => detailOrder.value, () => detailPosition.value ?? 1);
  const overview = overviewRead.data, results = scores.data;
  const loading = computed(() => overviewRead.loading.value || scores.loading.value || details.loading.value);
  const failures = computed(() => [
    { section: "得分分布与逐题表现", message: overviewRead.error.value, asOf: overview.value?.asOf },
    { section: "学生得分", message: scores.refreshError.value, asOf: results.value?.asOf },
  ].filter(failure => failure.message));
  const sortedQuestions = computed(() => {
    const questions = overview.value?.questions ?? [];
    const sort = location.value.questionSort;
    if (!sort || sort === "paper") return questions;
    return [...questions].sort((a, b) => {
      if (a.rate === null) return b.rate === null ? a.order - b.order : 1;
      if (b.rate === null) return -1;
      return (sort === "rate_asc" ? a.rate - b.rate : b.rate - a.rate) || a.order - b.order;
    });
  });
  const inspectionStream = computed(() => detailPosition.value === undefined ? scores : details);
  const inspectionPage = computed(() => detailPosition.value ?? location.value.page);
  const inspectionResults = computed(() => inspectionStream.value.pageAt(inspectionPage.value));
  const inspectionLoading = computed(() => inspectionStream.value.pageLoading(inspectionPage.value));
  const inspectionError = computed(() => inspectionStream.value.pageError(inspectionPage.value));
  const selection = computed(() => {
    const id = location.value.answerId;
    if (!id) return null;
    for (const row of inspectionResults.value?.items ?? []) {
      const cell = row.cells.find(cell => cell.answerId === id);
      if (cell) return { row, cell };
    }
    return null;
  });
  const inspectionTarget = computed(() => {
    const selected = selection.value;
    if (selected) return {
      taskStudentId: selected.row.taskStudentId, paperItemId: selected.cell.paperItemId, student: selected.row.student,
    };
    const { taskStudentId, paperItemId } = location.value;
    if (inspectionResults.value && taskStudentId && paperItemId) return { taskStudentId, paperItemId };
    return null;
  });
  function clearAnswers() { answerSequence++; answerController?.abort(); answer.value = null; answerLoading.value = false; answerError.value = ""; }
  function clear() {
    overviewRead.clear();
    scores.clear();
    details.clear();
    clearAnswers();
    paperSequence++;
    paperController?.abort();
    paper.value = null;
    paperError.value = "";
    paperLoading.value = false;
  }
  function refreshAll(background: boolean) {
    return Promise.all([overviewRead.load(background), scores.refresh(background), details.refresh(background)]);
  }
  async function load() {
    const answerId = answer.value?.answerId;
    await refreshAll(false);
    if (answerId && answer.value?.answerId === answerId) await inspect(true);
  }
  let refreshTimer: ReturnType<typeof setTimeout> | undefined;
  function canAutoRefresh() {
    return typeof document !== "undefined" && document.visibilityState === "visible"
      && !!task.value && !!session.user && !session.checking && !session.error;
  }
  function scheduleRefresh() {
    clearTimeout(refreshTimer);
    if (canAutoRefresh()) refreshTimer = setTimeout(() => {
      if (canAutoRefresh()) void refreshAll(true);
      scheduleRefresh();
    }, refreshInterval);
  }
  function refreshWhenVisible() {
    if (canAutoRefresh()) void refreshAll(true);
    scheduleRefresh();
  }
  async function inspect(background = false) {
    const current = task.value, target = inspectionTarget.value;
    const { answerId, classId } = location.value;
    if (!current || !target || !answerId || !session.user || session.checking || session.error) {
      clearAnswers();
      return;
    }
    const retain = background && answer.value?.answerId === answerId;
    if (retain) answerController?.abort();
    else clearAnswers();
    const abort = new AbortController();
    answerController = abort;
    const ticket = ++answerSequence, owner = session.workspaceEpoch, epoch = session.scopeEpoch;
    answerLoading.value = !retain;
    try {
      const value = await grading.answer(current.taskId, answerId, abort.signal, true);
      assertTeacherAnswer(value, current, {
        answerId, classId, taskStudentId: target.taskStudentId, paperItemId: target.paperItemId, includeExplanation: true,
      });
      if (target.student && Object.entries(target.student).some(([key, expected]) => value.student[key as keyof typeof value.student] !== expected)) invalidAnalysis();
      if (ticket !== answerSequence || owner !== session.workspaceEpoch || epoch !== session.scopeEpoch
          || session.checking || location.value.answerId !== answerId || location.value.classId !== classId) return;
      answer.value = value;
    }
    catch (failure) { if (!retain && ticket === answerSequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) answerError.value = liveErrorMessage(failure); }
    finally { if (ticket === answerSequence) answerLoading.value = false; }
  }
  async function loadPaper() {
    const current = task.value; if (!current || paper.value || paperLoading.value || !session.user || session.checking || session.error) return;
    const abort = new AbortController(); paperController = abort; const ticket = ++paperSequence, owner = session.workspaceEpoch, epoch = session.scopeEpoch; paperLoading.value = true; paperError.value = "";
    try { const value = await papers.get(current.paperId, abort.signal); assertPaperDetail(value); if (value.id !== current.paperId || value.createdBy !== current.publishedBy || value.subject !== current.subject || value.questionCount !== current.questions.length || value.fullScore !== current.paper.fullScore || value.items.some((item, index) => item.paperItemId !== current.questions[index]?.paperItemId || item.score !== current.questions[index]?.score || item.content.questionType !== current.questions[index]?.questionType)) invalidAnalysis(); if (ticket !== paperSequence || owner !== session.workspaceEpoch || epoch !== session.scopeEpoch || session.checking) return; paper.value = value; }
    catch (failure) { if (ticket === paperSequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) paperError.value = liveErrorMessage(failure); }
    finally { if (ticket === paperSequence) paperLoading.value = false; }
  }
  function navigate(change: Partial<AnalysisLocation>) {
    const next = { ...location.value, ...change };
    if (!next.answerId || next.matrixDisplay !== "table") next.detailPage = undefined;
    if (!next.answerId) {
      next.taskStudentId = undefined;
      next.paperItemId = undefined;
    }
    return router.replace({ query: analysisQuery(next) });
  }
  function changeClass(classId: string) { return navigate({ classId: classId || undefined, page: 1, answerId: undefined }); }
  function openAnswer(row: ResultRow, cell: ResultCell, matrixDisplay?: AnalysisLocation["matrixDisplay"]) {
    if (row.answerStatus !== "submitted" || !cell.answerId) return;
    const inMatrix = matrixDisplay === "table";
    const page = (inMatrix ? details : scores).pageFor(row);
    if (page === undefined) return;
    const sort = inMatrix ? detailOrder.value : scoreOrder.value;
    const reference = sort === "number" ? { taskStudentId: undefined, paperItemId: undefined }
      : { taskStudentId: row.taskStudentId, paperItemId: cell.paperItemId };
    if (inMatrix) {
      return navigate({ answerId: cell.answerId, matrixDisplay, detailPage: page, ...reference });
    }
    return navigate({ answerId: cell.answerId, matrixDisplay: undefined, page, ...reference });
  }
  function retryInspection() {
    if (inspectionStream.value.refreshError.value) return inspectionStream.value.refresh();
    return inspectionError.value ? inspectionStream.value.readPage(inspectionPage.value, true) : inspect();
  }
  function gradingTarget(question?: QuestionAnalysis) {
    const current = task.value!;
    const analysisReturn = router.resolve({ path: `/live/teacher/tasks/${current.taskId}/analysis`, query: analysisQuery(location.value) }).fullPath;
    return { path: `/live/teacher/tasks/${current.taskId}/grading`, query: { ...(location.value.classId ? { classId: location.value.classId } : {}), mode: question ? "question" : "student", reviewStatus: "all", ...(question ? { paperItemId: question.paperItemId } : answer.value ? { taskStudentId: answer.value.taskStudentId, paperItemId: answer.value.paperItemId, answerId: answer.value.answerId } : {}), analysisReturn, ...(location.value.returnTo ? { returnTo: location.value.returnTo } : {}) } };
  }
  watch([() => session.workspaceEpoch, () => task.value?.taskId], clear, { flush: "sync" });
  watch([overviewKey, ...sessionState], () => void overviewRead.load(), { immediate: true });
  watch([overviewKey, ...sessionState], scheduleRefresh, { immediate: true });
  const inspectionKey = computed(() => JSON.stringify([location.value.answerId, location.value.classId, inspectionTarget.value?.taskStudentId, inspectionTarget.value?.paperItemId, session.checking, session.scopeEpoch]));
  watch([inspectionKey, () => selection.value?.cell.score], ([key], [previous]) => { void inspect(key === previous); });
  if (typeof document !== "undefined") document.addEventListener("visibilitychange", refreshWhenVisible);
  onScopeDispose(() => {
    clearTimeout(refreshTimer);
    if (typeof document !== "undefined") document.removeEventListener("visibilitychange", refreshWhenVisible);
    clear();
  });
  return {
    task, location, overview, results, details: details.data, sortedQuestions,
    scoresCurrent: scores.currentOrder, scoresHasMore: scores.hasMore, scoresLoading: scores.loadingMore, scoreError: scores.moreError, loadMoreScores: scores.loadMore, loadedScorePages: scores.loadedPages,
    detailsCurrent: details.currentOrder, detailsHasMore: details.hasMore, detailLoading: details.loadingMore, detailError: computed(() => details.refreshError.value || details.moreError.value), loadMoreDetails: details.loadMore, loadedDetailPages: details.loadedPages,
    answer, paper, loading, failures, inspectionTarget, inspectionLoading, inspectionError, answerLoading, answerError, paperLoading, paperError,
    selection, load, retryInspection, loadPaper, navigate, changeClass, openAnswer, gradingTarget,
  };
}
