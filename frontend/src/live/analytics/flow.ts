import { computed, onUnmounted, ref, shallowRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useLiveSession } from "../session";
import { liveErrorMessage, StaleSessionError } from "../http";
import { useTaskContext } from "../tasks/detail-flow";
import { usePaperApi } from "../papers/api";
import { assertPaperDetail } from "../papers/model";
import type { PaperDetail } from "../papers/types";
import { useGradingApi } from "../grading/api";
import { assertTeacherAnswer } from "../grading/model";
import type { TeacherAnswer } from "../grading/types";
import { useAnalyticsApi } from "./api";
import { analysisLocation, analysisQuery, requestKey } from "./location";
import { assertAnalysis, assertResults, invalidAnalysis } from "./model";
import type { AnalysisLocation, QuestionAnalysis, ResultCell, ResultRow, TaskAnalysis, TaskResultsPage } from "./types";
export function useAnalytics() {
  const route = useRoute(), router = useRouter(), session = useLiveSession(), { task } = useTaskContext(), api = useAnalyticsApi(), grading = useGradingApi(), papers = usePaperApi();
  const location = computed(() => analysisLocation(route.query)), overview = shallowRef<TaskAnalysis | null>(null), results = shallowRef<TaskResultsPage | null>(null), answer = shallowRef<TeacherAnswer | null>(null), paper = shallowRef<PaperDetail | null>(null);
  const loading = ref(false), error = ref(""), answerLoading = ref(false), answerError = ref(""), paperLoading = ref(false), paperError = ref("");
  let sequence = 0, answerSequence = 0, paperSequence = 0, controller: AbortController | undefined, answerController: AbortController | undefined, paperController: AbortController | undefined, loadedKey = "";
  const columns = computed(() => results.value?.questions ?? overview.value?.questions ?? []);
  const questionPages = computed(() => Math.max(1, Math.ceil(columns.value.length / 20)));
  const questionPage = computed(() => Math.min(location.value.questionPage, questionPages.value));
  const visibleQuestions = computed(() => overview.value?.questions.slice((questionPage.value - 1) * 20, questionPage.value * 20) ?? []);
  const visibleColumns = computed(() => results.value?.questions.slice((questionPage.value - 1) * 20, questionPage.value * 20) ?? []);
  const asOf = computed(() => location.value.view === "overview" ? overview.value?.asOf : results.value?.asOf);
  const selection = computed(() => { const id = location.value.answerId; if (!id || location.value.view !== "matrix") return null; for (const row of results.value?.items ?? []) { const cell = row.cells.find(c => c.answerId === id); if (cell) return { row, cell }; } return null; });
  function clearAnswers() { answerSequence++; answerController?.abort(); answer.value = null; answerLoading.value = false; answerError.value = ""; }
  function clear() { sequence++; controller?.abort(); overview.value = null; results.value = null; error.value = ""; loading.value = false; loadedKey = ""; clearAnswers(); paperSequence++; paperController?.abort(); paper.value = null; paperError.value = ""; paperLoading.value = false; }
  async function load() {
    const current = task.value, filters = { ...location.value };
    if (!current || !session.user || session.checking || session.error) return;
    const key = requestKey(current.taskId, filters); if (key !== loadedKey) { overview.value = null; results.value = null; clearAnswers(); }
    controller?.abort(); const abort = new AbortController(); controller = abort; const ticket = ++sequence, owner = session.workspaceEpoch, epoch = session.scopeEpoch; loading.value = true; error.value = "";
    try {
      if (filters.view === "overview") { const data = await api.analysis(current.taskId, filters, abort.signal); assertAnalysis(data, current, filters); if (ticket !== sequence || owner !== session.workspaceEpoch || epoch !== session.scopeEpoch || session.checking) return; overview.value = data; results.value = null; }
      else { const data = await api.results(current.taskId, filters, abort.signal); assertResults(data, current, filters); if (ticket !== sequence || owner !== session.workspaceEpoch || epoch !== session.scopeEpoch || session.checking) return; results.value = data; overview.value = null; if (data.total && data.page > Math.ceil(data.total / data.pageSize)) { await navigate({ page: Math.ceil(data.total / data.pageSize), answerId: undefined }); return; } }
      loadedKey = key;
    } catch (failure) { if (ticket === sequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure); }
    finally { if (ticket === sequence) loading.value = false; }
  }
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
  function changeView(view: AnalysisLocation["view"]) { return navigate({ view, matrixDisplay: undefined, answerId: undefined }); }
  function openAnswer(row: ResultRow, cell: ResultCell, matrixDisplay?: AnalysisLocation["matrixDisplay"]) {
    if (row.answerStatus === "submitted" && cell.answerId) return navigate({ answerId: cell.answerId, matrixDisplay });
  }
  function gradingTarget(question?: QuestionAnalysis) {
    const current = task.value!;
    const analysisReturn = router.resolve({ path: `/live/teacher/tasks/${current.taskId}/analysis`, query: analysisQuery(location.value) }).fullPath;
    return { path: `/live/teacher/tasks/${current.taskId}/grading`, query: { ...(location.value.classId ? { classId: location.value.classId } : {}), mode: question ? "question" : "student", reviewStatus: "all", ...(question ? { paperItemId: question.paperItemId } : answer.value ? { taskStudentId: answer.value.taskStudentId, paperItemId: answer.value.paperItemId, answerId: answer.value.answerId } : {}), analysisReturn } };
  }
  watch(() => JSON.stringify([session.workspaceEpoch, task.value?.taskId]), clear);
  watch(() => JSON.stringify([task.value?.taskId, location.value.view, location.value.classId, ...(location.value.view === "matrix" ? [location.value.page, location.value.pageSize] : []), session.scopeEpoch, session.checking, session.error]), load, { immediate: true });
  watch(() => JSON.stringify([location.value.answerId, selection.value?.row.taskStudentId, results.value?.asOf, session.checking, session.scopeEpoch]), inspect);
  onUnmounted(clear);
  return { task, location, overview, results, answer, paper, loading, error, answerLoading, answerError, paperLoading, paperError, questionPages, questionPage, visibleQuestions, visibleColumns, asOf, selection, load, inspect, loadPaper, navigate, changeClass, changeView, openAnswer, gradingTarget };
}
