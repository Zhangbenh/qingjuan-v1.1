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
import type { AnalysisLocation, QuestionAnalysis, ResultCell, ResultRow, TaskAnalysis, TaskResultsPage } from "./types";

const detailPageSize = 50;

export function useAnalytics() {
  const route = useRoute(), router = useRouter(), session = useLiveSession(), { task } = useTaskContext(), api = useAnalyticsApi(), grading = useGradingApi(), papers = usePaperApi();
  const location = computed(() => analysisLocation(route.query));
  const answer = shallowRef<TeacherAnswer | null>(null), paper = shallowRef<PaperDetail | null>(null);
  const answerLoading = ref(false), answerError = ref(""), paperLoading = ref(false), paperError = ref("");
  let answerSequence = 0, paperSequence = 0, answerController: AbortController | undefined, paperController: AbortController | undefined;
  const overviewKey = computed(() => JSON.stringify([task.value?.taskId, location.value.classId]));
  const resultsKey = computed(() => JSON.stringify([overviewKey.value, location.value.page, location.value.pageSize]));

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
  async function readResults(current: TaskDetail, filters: AnalysisLocation, signal: AbortSignal) {
    const data = await api.results(current.taskId, filters, signal);
    assertResults(data, current, filters);
    return data;
  }
  const resultsRead = scopedRead<TaskResultsPage>(() => resultsKey.value, readResults);
  const detailPages = shallowReactive(new Map<number, TaskResultsPage>());
  const detailRequests = shallowReactive(new Map<number, AbortController>());
  const detailErrors = shallowReactive(new Map<number, string>());
  const lastDetailPage = computed(() => {
    const total = task.value?.classes
      .filter(group => !location.value.classId || group.classId === location.value.classId)
      .reduce((sum, group) => sum + group.expected, 0) ?? 0;
    return Math.max(1, Math.ceil(total / detailPageSize));
  });
  const nextDetailPage = computed(() => {
    let page = 1;
    while (detailPages.has(page)) page++;
    return page;
  });
  const details = computed(() => {
    const first = detailPages.get(1);
    if (!first) return null;
    const items: ResultRow[] = [];
    for (let page = 1; page < nextDetailPage.value; page++) {
      items.push(...detailPages.get(page)!.items);
    }
    return { questions: first.questions, items, total: first.total };
  });
  const detailsHasMore = computed(() => !!details.value && nextDetailPage.value <= lastDetailPage.value);
  const detailLoading = computed(() => detailRequests.has(nextDetailPage.value));
  const detailErrorPage = computed(() =>
    detailErrors.has(nextDetailPage.value) ? nextDetailPage.value : [...detailErrors.keys()].find(page => page < nextDetailPage.value));
  const detailError = computed(() => detailErrorPage.value === undefined ? "" : detailErrors.get(detailErrorPage.value) ?? "");
  const inspectionPage = computed(() => location.value.detailPage);

  async function loadDetailPage(page: number, refresh = false) {
    const current = task.value;
    if (!current || !session.user || session.checking || session.error || page > lastDetailPage.value
        || detailRequests.has(page) || (!refresh && detailPages.has(page))) return;
    const key = overviewKey.value, owner = session.workspaceEpoch, epoch = session.scopeEpoch;
    const filters = { ...location.value, page, pageSize: detailPageSize };
    const abort = new AbortController();
    detailRequests.set(page, abort);
    detailErrors.delete(page);
    const currentRequest = () => detailRequests.get(page) === abort && key === overviewKey.value
      && owner === session.workspaceEpoch && epoch === session.scopeEpoch && !session.checking;
    try {
      const data = await readResults(current, filters, abort.signal);
      if (currentRequest()) detailPages.set(page, data);
    } catch (failure) {
      if (currentRequest() && !(failure instanceof StaleSessionError)) detailErrors.set(page, liveErrorMessage(failure));
    } finally {
      if (detailRequests.get(page) === abort) detailRequests.delete(page);
    }
  }

  function cancelDetailsRequests() {
    for (const request of detailRequests.values()) request.abort();
    detailRequests.clear();
  }

  function clearDetails() {
    cancelDetailsRequests();
    detailPages.clear();
    detailErrors.clear();
  }

  async function refreshDetails() {
    if (!task.value || !session.user || session.checking || session.error) return;
    const key = overviewKey.value, owner = session.workspaceEpoch, epoch = session.scopeEpoch;
    const pages = new Set([1, ...detailPages.keys()]);
    const selectedPage = inspectionPage.value;
    if (selectedPage && !pages.has(selectedPage)) void loadDetailPage(selectedPage);
    for (const page of pages) {
      if (key !== overviewKey.value || owner !== session.workspaceEpoch || epoch !== session.scopeEpoch) return;
      await loadDetailPage(page, true);
    }
  }

  function loadMoreDetails() {
    const retryPage = detailErrorPage.value;
    return retryPage === undefined ? loadDetailPage(nextDetailPage.value) : loadDetailPage(retryPage, true);
  }

  const overview = overviewRead.data, results = resultsRead.data;
  const loading = computed(() => overviewRead.loading.value || resultsRead.loading.value);
  const failures = computed(() => [
    { section: "得分分布与逐题表现", message: overviewRead.error.value, asOf: overview.value?.asOf },
    { section: "学生得分", message: resultsRead.error.value, asOf: results.value?.asOf },
  ].filter(failure => failure.message));
  const questionPages = computed(() => Math.max(1, Math.ceil((overview.value?.questions.length ?? 0) / 20)));
  const questionPage = computed(() => Math.min(location.value.questionPage, questionPages.value));
  const visibleQuestions = computed(() => overview.value?.questions.slice((questionPage.value - 1) * 20, questionPage.value * 20) ?? []);
  const inspectionResults = computed(() => inspectionPage.value === undefined ? results.value : detailPages.get(inspectionPage.value));
  const inspectionLoading = computed(() => {
    const page = inspectionPage.value;
    return page === undefined ? resultsRead.loading.value : detailRequests.has(page);
  });
  const inspectionError = computed(() => inspectionPage.value === undefined ? "" : detailErrors.get(inspectionPage.value) ?? "");
  const selection = computed(() => { const id = location.value.answerId; if (!id) return null; for (const row of inspectionResults.value?.items ?? []) { const cell = row.cells.find(c => c.answerId === id); if (cell) return { row, cell }; } return null; });
  function clearAnswers() { answerSequence++; answerController?.abort(); answer.value = null; answerLoading.value = false; answerError.value = ""; }
  function clear() {
    overviewRead.clear();
    resultsRead.clear();
    clearDetails();
    clearAnswers();
    paperSequence++;
    paperController?.abort();
    paper.value = null;
    paperError.value = "";
    paperLoading.value = false;
  }
  function load() { return Promise.all([overviewRead.load(), resultsRead.load(), refreshDetails()]); }
  async function inspect() {
    const current = task.value, selected = selection.value; clearAnswers(); if (!current || !selected || !session.user || session.checking || session.error) return;
    const abort = new AbortController(); answerController = abort; const ticket = ++answerSequence, owner = session.workspaceEpoch, epoch = session.scopeEpoch; answerLoading.value = true;
    try { const value = await grading.answer(current.taskId, selected.cell.answerId!, abort.signal); assertTeacherAnswer(value, current, { answerId: selected.cell.answerId!, taskStudentId: selected.row.taskStudentId, paperItemId: selected.cell.paperItemId, classId: location.value.classId }); if (Object.entries(selected.row.student).some(([key, expected]) => value.student[key as keyof typeof value.student] !== expected)) invalidAnalysis(); if (ticket !== answerSequence || owner !== session.workspaceEpoch || epoch !== session.scopeEpoch || session.checking) return; answer.value = value; }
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
    return router.replace({ query: analysisQuery(next) });
  }
  function changeClass(classId: string) { return navigate({ classId: classId || undefined, page: 1, answerId: undefined }); }
  function openAnswer(row: ResultRow, cell: ResultCell, matrixDisplay?: AnalysisLocation["matrixDisplay"]) {
    if (row.answerStatus !== "submitted" || !cell.answerId) return;
    const index = matrixDisplay === "table" ? details.value?.items.findIndex(item => item.taskStudentId === row.taskStudentId) : undefined;
    const detailPage = index !== undefined && index >= 0 ? Math.floor(index / detailPageSize) + 1 : undefined;
    return navigate({ answerId: cell.answerId, matrixDisplay, detailPage });
  }
  function retryInspection() {
    const page = inspectionPage.value;
    return page !== undefined && inspectionError.value ? loadDetailPage(page, true) : inspect();
  }
  function gradingTarget(question?: QuestionAnalysis) {
    const current = task.value!;
    const analysisReturn = router.resolve({ path: `/live/teacher/tasks/${current.taskId}/analysis`, query: analysisQuery(location.value) }).fullPath;
    return { path: `/live/teacher/tasks/${current.taskId}/grading`, query: { ...(location.value.classId ? { classId: location.value.classId } : {}), mode: question ? "question" : "student", reviewStatus: "all", ...(question ? { paperItemId: question.paperItemId } : answer.value ? { taskStudentId: answer.value.taskStudentId, paperItemId: answer.value.paperItemId, answerId: answer.value.answerId } : {}), analysisReturn } };
  }
  watch([() => session.workspaceEpoch, () => task.value?.taskId], clear, { flush: "sync" });
  watch(resultsKey, clearAnswers, { flush: "sync" });
  watch(overviewKey, clearDetails, { flush: "sync" });
  watch(() => session.scopeEpoch, cancelDetailsRequests, { flush: "sync" });
  const sessionState = [() => session.scopeEpoch, () => session.checking, () => session.error] as const;
  watch([overviewKey, ...sessionState], overviewRead.load, { immediate: true });
  watch([resultsKey, ...sessionState], resultsRead.load, { immediate: true });
  watch([overviewKey, ...sessionState], refreshDetails, { immediate: true });
  watch(inspectionPage, page => { if (page !== undefined) void loadDetailPage(page); });
  watch([inspectionPage, nextDetailPage], ([selected, next]) => {
    if (selected && selected <= lastDetailPage.value && next > 1 && next < selected && !detailErrors.has(next)) void loadDetailPage(next);
  });
  watch(results, data => {
    if (!data?.total) return;
    const lastPage = Math.ceil(data.total / data.pageSize);
    if (data.page > lastPage) void navigate({ page: lastPage, answerId: undefined });
  });
  watch(() => JSON.stringify([location.value.answerId, selection.value?.row.taskStudentId, inspectionResults.value?.asOf, session.checking, session.scopeEpoch]), inspect);
  onUnmounted(clear);
  return { task, location, overview, results, details, detailsHasMore, detailLoading, detailError, answer, paper, loading, failures, inspectionLoading, inspectionError, answerLoading, answerError, paperLoading, paperError, questionPages, questionPage, visibleQuestions, selection, load, loadMoreDetails, retryInspection, loadPaper, navigate, changeClass, openAnswer, gradingTarget };
}
