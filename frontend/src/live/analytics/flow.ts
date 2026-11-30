import { computed, onUnmounted, ref, shallowReactive, shallowRef, watch } from "vue";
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

export function useAnalytics() {
  const route = useRoute(), router = useRouter(), session = useLiveSession(), { task } = useTaskContext(), api = useAnalyticsApi(), grading = useGradingApi(), papers = usePaperApi();
  const location = computed(() => analysisLocation(route.query));
  const answer = shallowRef<TeacherAnswer | null>(null), paper = shallowRef<PaperDetail | null>(null);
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

    async function load() {
      const current = task.value, filters = location.value;
      if (!current || !session.user || session.checking || session.error) return;
      const requestedKey = key(), owner = session.workspaceEpoch, epoch = session.scopeEpoch;
      if (requestedKey !== loadedKey) data.value = null;
      controller?.abort();
      const abort = new AbortController();
      controller = abort;
      loading.value = true;
      error.value = "";
      const currentRequest = () => controller === abort && requestedKey === key()
        && owner === session.workspaceEpoch && epoch === session.scopeEpoch && !session.checking;
      try {
        const value = await read(current, filters, abort.signal);
        if (!currentRequest()) return;
        loadedKey = requestedKey;
        data.value = value;
      } catch (failure) {
        if (currentRequest() && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure);
      } finally {
        if (controller === abort) loading.value = false;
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
    const pages = shallowReactive(new Map<number, TaskResultsPage>());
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
      while (pages.has(page)) page++;
      return page;
    });
    const data = computed(() => {
      const first = pages.get(1);
      if (!first) return null;
      const rows = new Map<string, ResultRow>();
      for (let page = 1; page < nextPage.value; page++) {
        for (const row of pages.get(page)!.items) {
          if (!rows.has(row.taskStudentId)) rows.set(row.taskStudentId, row);
        }
      }
      return { ...first, items: Array.from(rows.values()) };
    });
    const hasMore = computed(() => !!data.value && nextPage.value <= lastPage.value);
    const loading = computed(() => requests.has(nextPage.value));
    const errorPage = computed(() => errors.has(nextPage.value) ? nextPage.value : [...errors.keys()].find(page => page < nextPage.value));
    const error = computed(() => errorPage.value === undefined ? "" : errors.get(errorPage.value) ?? "");
    const moreError = computed(() => data.value ? errors.get(nextPage.value) ?? "" : "");
    const refreshError = computed(() => errors.get(1) ?? [...errors].find(([page]) => pages.has(page))?.[1] ?? "");

    async function readPage(page: number, refresh = false) {
      const current = task.value;
      if (!current || !session.user || session.checking || session.error || page > lastPage.value
        || requests.has(page) || (!refresh && pages.has(page))) return;
      const scope = key.value, owner = session.workspaceEpoch, epoch = session.scopeEpoch;
      const filters: StudentResultsFilters = { classId: location.value.classId, page, pageSize: pageSize(), sort: sort() };
      const abort = new AbortController();
      requests.set(page, abort);
      errors.delete(page);
      const currentRequest = () => requests.get(page) === abort && scope === key.value
        && owner === session.workspaceEpoch && epoch === session.scopeEpoch && !session.checking;
      try {
        const packet = await api.results(current.taskId, filters, abort.signal);
        assertResults(packet, current, filters);
        if (currentRequest()) pages.set(page, packet);
      } catch (failure) {
        if (currentRequest() && !(failure instanceof StaleSessionError)) errors.set(page, liveErrorMessage(failure));
      } finally {
        if (requests.get(page) === abort) requests.delete(page);
      }
    }

    function cancel() {
      for (const request of requests.values()) request.abort();
      requests.clear();
    }

    function clear() {
      cancel();
      pages.clear();
      errors.clear();
    }

    async function refresh() {
      if (!task.value || !session.user || session.checking || session.error) return;
      const scope = key.value, owner = session.workspaceEpoch, epoch = session.scopeEpoch;
      const loaded = new Set([1, ...pages.keys()]);
      const focusedPage = anchor();
      if (focusedPage > 1 && !loaded.has(focusedPage)) void readPage(focusedPage);
      for (const page of loaded) {
        if (scope !== key.value || owner !== session.workspaceEpoch || epoch !== session.scopeEpoch) return;
        await readPage(page, true);
      }
    }

    function loadMore() {
      const failed = errorPage.value;
      return failed === undefined ? readPage(nextPage.value) : readPage(failed, true);
    }

    function pageFor(row: ResultRow) {
      for (const [page, packet] of pages) if (packet.items.some(item => item.taskStudentId === row.taskStudentId)) return page;
      return 1;
    }

    watch(key, clear, { flush: "sync" });
    watch(() => session.scopeEpoch, cancel, { flush: "sync" });
    watch([key, ...sessionState], refresh, { immediate: true });
    watch(anchor, page => { if (page > 1) void readPage(page); });
    watch([anchor, nextPage], ([page, next]) => {
      if (page <= lastPage.value && next > 1 && next < page && !errors.has(next)) void readPage(next);
    });

    return { data, hasMore, loading, error, moreError, refreshError, requests, errors, pages, clear, readPage, refresh, loadMore, pageFor };
  }

  const detailPosition = computed(() => location.value.detailPage);
  const scores = resultStream(() => location.value.pageSize, () => scoreOrder.value, () => location.value.page);
  const details = resultStream(() => detailPageSize, () => detailOrder.value, () => detailPosition.value ?? 1);
  const overview = overviewRead.data, results = scores.data;
  const loading = computed(() => overviewRead.loading.value || scores.loading.value);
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
  const inspectionResults = computed(() => inspectionStream.value.pages.get(inspectionPage.value));
  const inspectionLoading = computed(() => inspectionStream.value.requests.has(inspectionPage.value));
  const inspectionError = computed(() => inspectionStream.value.errors.get(inspectionPage.value) ?? "");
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
  function load() { return Promise.all([overviewRead.load(), scores.refresh(), details.refresh()]); }
  async function inspect() {
    const current = task.value, target = inspectionTarget.value;
    const { answerId, classId } = location.value;
    clearAnswers();
    if (!current || !target || !answerId || !session.user || session.checking || session.error) return;
    const abort = new AbortController();
    answerController = abort;
    const ticket = ++answerSequence, owner = session.workspaceEpoch, epoch = session.scopeEpoch;
    answerLoading.value = true;
    try {
      const value = await grading.answer(current.taskId, answerId, abort.signal);
      assertTeacherAnswer(value, current, { answerId, classId, taskStudentId: target.taskStudentId, paperItemId: target.paperItemId });
      if (target.student && Object.entries(target.student).some(([key, expected]) => value.student[key as keyof typeof value.student] !== expected)) invalidAnalysis();
      if (ticket !== answerSequence || owner !== session.workspaceEpoch || epoch !== session.scopeEpoch
          || session.checking || location.value.answerId !== answerId || location.value.classId !== classId) return;
      answer.value = value;
    }
    catch (failure) { if (ticket === answerSequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) answerError.value = liveErrorMessage(failure); }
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
    const sort = matrixDisplay === "table" ? detailOrder.value : scoreOrder.value;
    const reference = sort === "number" ? { taskStudentId: undefined, paperItemId: undefined }
      : { taskStudentId: row.taskStudentId, paperItemId: cell.paperItemId };
    if (matrixDisplay === "table") {
      return navigate({ answerId: cell.answerId, matrixDisplay, detailPage: details.pageFor(row), ...reference });
    }
    return navigate({ answerId: cell.answerId, matrixDisplay: undefined, page: scores.pageFor(row), ...reference });
  }
  function retryInspection() {
    return inspectionError.value ? inspectionStream.value.readPage(inspectionPage.value, true) : inspect();
  }
  function gradingTarget(question?: QuestionAnalysis) {
    const current = task.value!;
    const analysisReturn = router.resolve({ path: `/live/teacher/tasks/${current.taskId}/analysis`, query: analysisQuery(location.value) }).fullPath;
    return { path: `/live/teacher/tasks/${current.taskId}/grading`, query: { ...(location.value.classId ? { classId: location.value.classId } : {}), mode: question ? "question" : "student", reviewStatus: "all", ...(question ? { paperItemId: question.paperItemId } : answer.value ? { taskStudentId: answer.value.taskStudentId, paperItemId: answer.value.paperItemId, answerId: answer.value.answerId } : {}), analysisReturn } };
  }
  watch([() => session.workspaceEpoch, () => task.value?.taskId], clear, { flush: "sync" });
  watch([overviewKey, ...sessionState], overviewRead.load, { immediate: true });
  watch(() => JSON.stringify([location.value.answerId, inspectionTarget.value?.taskStudentId, inspectionTarget.value?.paperItemId, inspectionResults.value?.asOf, session.checking, session.scopeEpoch]), inspect);
  onUnmounted(clear);
  return {
    task, location, overview, results, details: details.data, sortedQuestions,
    scoresHasMore: scores.hasMore, scoresLoading: scores.loading, scoreError: scores.moreError, loadMoreScores: scores.loadMore,
    detailsHasMore: details.hasMore, detailLoading: details.loading, detailError: details.error, loadMoreDetails: details.loadMore,
    answer, paper, loading, failures, inspectionTarget, inspectionLoading, inspectionError, answerLoading, answerError, paperLoading, paperError,
    selection, load, retryInspection, loadPaper, navigate, changeClass, openAnswer, gradingTarget,
  };
}
