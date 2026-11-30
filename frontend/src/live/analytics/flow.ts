import { computed, onUnmounted, ref, shallowRef, watch } from "vue";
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
  const resultsRead = scopedRead<TaskResultsPage>(() => resultsKey.value, async (current, filters, signal) => {
    const data = await api.results(current.taskId, filters, signal);
    assertResults(data, current, filters);
    return data;
  });
  const overview = overviewRead.data, results = resultsRead.data;
  const loading = computed(() => overviewRead.loading.value || resultsRead.loading.value);
  const failures = computed(() => [
    { section: "得分分布与逐题表现", message: overviewRead.error.value, asOf: overview.value?.asOf },
    { section: "学生得分与成绩明细", message: resultsRead.error.value, asOf: results.value?.asOf },
  ].filter(failure => failure.message));
  const questionPages = computed(() => Math.max(1, Math.ceil((overview.value?.questions.length ?? 0) / 20)));
  const questionPage = computed(() => Math.min(location.value.questionPage, questionPages.value));
  const visibleQuestions = computed(() => overview.value?.questions.slice((questionPage.value - 1) * 20, questionPage.value * 20) ?? []);
  const selection = computed(() => { const id = location.value.answerId; if (!id) return null; for (const row of results.value?.items ?? []) { const cell = row.cells.find(c => c.answerId === id); if (cell) return { row, cell }; } return null; });
  function clearAnswers() { answerSequence++; answerController?.abort(); answer.value = null; answerLoading.value = false; answerError.value = ""; }
  function clear() {
    overviewRead.clear();
    resultsRead.clear();
    clearAnswers();
    paperSequence++;
    paperController?.abort();
    paper.value = null;
    paperError.value = "";
    paperLoading.value = false;
  }
  function load() { return Promise.all([overviewRead.load(), resultsRead.load()]); }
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
  function navigate(change: Partial<AnalysisLocation>) { return router.replace({ query: analysisQuery({ ...location.value, ...change }) }); }
  function changeClass(classId: string) { return navigate({ classId: classId || undefined, page: 1, answerId: undefined }); }
  function openAnswer(row: ResultRow, cell: ResultCell, matrixDisplay?: AnalysisLocation["matrixDisplay"]) {
    if (row.answerStatus === "submitted" && cell.answerId) return navigate({ answerId: cell.answerId, matrixDisplay });
  }
  function gradingTarget(question?: QuestionAnalysis) {
    const current = task.value!;
    const analysisReturn = router.resolve({ path: `/live/teacher/tasks/${current.taskId}/analysis`, query: analysisQuery(location.value) }).fullPath;
    return { path: `/live/teacher/tasks/${current.taskId}/grading`, query: { ...(location.value.classId ? { classId: location.value.classId } : {}), mode: question ? "question" : "student", reviewStatus: "all", ...(question ? { paperItemId: question.paperItemId } : answer.value ? { taskStudentId: answer.value.taskStudentId, paperItemId: answer.value.paperItemId, answerId: answer.value.answerId } : {}), analysisReturn } };
  }
  watch([() => session.workspaceEpoch, () => task.value?.taskId], clear, { flush: "sync" });
  watch(resultsKey, clearAnswers, { flush: "sync" });
  const sessionState = [() => session.scopeEpoch, () => session.checking, () => session.error] as const;
  watch([overviewKey, ...sessionState], overviewRead.load, { immediate: true });
  watch([resultsKey, ...sessionState], resultsRead.load, { immediate: true });
  watch(results, data => {
    if (!data?.total) return;
    const lastPage = Math.ceil(data.total / data.pageSize);
    if (data.page > lastPage) void navigate({ page: lastPage, answerId: undefined });
  });
  watch(() => JSON.stringify([location.value.answerId, selection.value?.row.taskStudentId, results.value?.asOf, session.checking, session.scopeEpoch]), inspect);
  onUnmounted(clear);
  return { task, location, overview, results, answer, paper, loading, failures, resultsLoading: resultsRead.loading, answerLoading, answerError, paperLoading, paperError, questionPages, questionPage, visibleQuestions, selection, load, inspect, loadPaper, navigate, changeClass, openAnswer, gradingTarget };
}
