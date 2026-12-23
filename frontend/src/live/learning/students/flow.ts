import { computed, onScopeDispose, reactive, ref, shallowRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { liveErrorMessage, StaleSessionError } from "../../http";
import { sameInstant } from "../../tasks/timing";
import { useLiveSession } from "../../session";
import { useTaskApi } from "../../tasks/api";
import { assertTaskDetail } from "../../tasks/model";
import type { TaskDetail } from "../../tasks/types";
import { useGradingApi } from "../../grading/api";
import { assertSubmission, assertTeacherAnswer } from "../../grading/model";
import type { Submission, TeacherAnswer } from "../../grading/types";
import { DEFAULT_SUBJECT, subjects } from "../../subjects";
import { useSubjectCatalog } from "../../subject-catalog";
import { resolveReturnTo } from "../../navigation/return-to";
import { useStudentLearningApi } from "./api";
import { isReviewLoss } from "./answer-review";
import { analysisLocation, analysisQuery, analysisRequest, dateRange, rangeDays, scopeError, studentListPath } from "./location";
import { assertStudentAnalysis, invalidStudentAnalysis, trendTasks } from "./model";
import { studentListTarget } from "./selection-memory";
import { ancestorNames, performanceRows } from "./knowledge-performance";
import type { StudentAnalysisLocation, StudentLearningAnalysis, StudentLearningTask } from "./types";

export function useStudentAnalysis() {
  const session = useLiveSession(), route = useRoute(), router = useRouter(), api = useStudentLearningApi(), tasks = useTaskApi(), grading = useGradingApi(), catalog = useSubjectCatalog();
  const owner = session.principalKey, actorId = session.user?.id, workspace = session.workspaceEpoch;
  const studentId = computed(() => String(route.params.studentId));
  const anchor = session.state?.serverTime ?? new Date().toISOString();
  const location = computed(() => analysisLocation(route.query, anchor)), data = shallowRef<StudentLearningAnalysis | null>(null), loading = ref(false), error = ref("");
  const form = reactive({ subject: "", fromDay: "", toDay: "" });
  const answer = shallowRef<(TeacherAnswer & { explanation?: string }) | null>(null), submission = shallowRef<Submission | null>(null), inspectionTask = shallowRef<TaskDetail | null>(null), answerLoading = ref(false), answerError = ref("");
  let alive = true, sequence = 0, inspectionSequence = 0, loadedKey = "", formKey = "", inspectionKey = "";
  let controller: AbortController | undefined, inspectionController: AbortController | undefined;
  const sameOwner = () => alive && !!owner && session.principalKey === owner && session.workspaceEpoch === workspace && session.user?.id === actorId && session.user?.role === "teacher" && !session.checking && !session.error;
  const request = computed(() => analysisRequest(location.value));
  const taskPageMatches = computed(() => data.value?.page === location.value.page && data.value?.pageSize === location.value.pageSize);
  const selection = computed(() => taskPageMatches.value ? data.value?.items.find(item => item.taskId === location.value.taskId && item.answerStatus === "submitted") ?? null : null);
  const knowledgeNode = computed(() => {
    const nodes = data.value?.knowledge ?? [];
    if (nodes.some(node => node.nodeId === location.value.knowledgeNode)) return location.value.knowledgeNode;
    // Older links locate the first item on a 20-row knowledge page.
    const rows = performanceRows(nodes, location.value.knowledgeView);
    const legacyPage = Math.min(location.value.knowledgePage, Math.ceil(rows.length / 20));
    return rows[(legacyPage - 1) * 20]?.nodeId;
  });
  const trend = computed(() => trendTasks(data.value?.recent.items ?? []));
  const reviewFocus = computed(() => {
    const nodes = data.value?.knowledge ?? [];
    return performanceRows(nodes, "point")
      .filter(node => node.rate < 80)
      .sort((a, b) => a.rate - b.rate || b.answerCount - a.answerCount || a.nodeId.localeCompare(b.nodeId))
      .slice(0, 10)
      .map(node => ({ ...node, path: ancestorNames(nodes, node).slice(-2).join(" / ") }));
  });
  const reviewLossPoints = computed(() => {
    const nodes = data.value?.knowledge ?? [];
    const byId = new Map(nodes.map(node => [node.nodeId, node]));
    return (data.value?.recentLossPoints ?? []).flatMap(loss => {
      const node = byId.get(loss.nodeId);
      return node ? [{ ...loss, name: node.name, path: ancestorNames(nodes, node).slice(-2).join(" / ") }] : [];
    });
  });
  const listTarget = computed(() => studentListTarget(owner));
  const paperReturn = computed(() => location.value.paperReturn ?? "");
  const paperTitle = computed(() => location.value.paperTitle ?? "");
  const contextualReturn = computed(() => {
    if (paperReturn.value) return null;
    const fallback = studentListTarget(owner);
    const fallbackPath = `${fallback.path}${Object.keys(fallback.query).length ? `?${new URLSearchParams(fallback.query as Record<string, string>)}` : ""}`;
    const resolved = resolveReturnTo(route.query, { to: fallbackPath, label: "← 返回学生选择" }, route.path);
    return resolved;
  });
  const inspectorOpen = computed(() => !!location.value.taskId);

  watch(() => JSON.stringify([studentId.value, location.value.subject, location.value.from, location.value.to]), key => {
    if (key === formKey) return; formKey = key;
    Object.assign(form, { subject: location.value.subject, ...rangeDays(location.value.from, location.value.to) });
  }, { immediate: true });
  function clearInspection() { inspectionSequence++; inspectionController?.abort(); answer.value = null; submission.value = null; inspectionTask.value = null; answerLoading.value = false; answerError.value = ""; inspectionKey = ""; }
  function clear() { sequence++; controller?.abort(); data.value = null; loading.value = false; error.value = ""; loadedKey = ""; clearInspection(); }
  async function load() {
    if (!sameOwner()) return;
    const currentStudent = studentId.value;
    const filters = { ...request.value }, key = JSON.stringify(filters);
    controller?.abort(); const ticket = ++sequence;
    if (key !== loadedKey) {
      const current = data.value?.scope;
      if (current && (current.subject !== filters.subject || !sameInstant(current.from, filters.from) || !sameInstant(current.to, filters.to))) data.value = null;
      clearInspection();
    }
    if (!location.value.subject) {
      loading.value = true; error.value = "";
      try {
        await catalog.load();
        if (ticket !== sequence || !sameOwner()) return;
        const subject = subjects.value.includes(DEFAULT_SUBJECT) ? DEFAULT_SUBJECT : subjects.value[0] ?? "";
        if (!subject) { data.value = null; loadedKey = ""; clearInspection(); error.value = "请选择分析学科。"; loading.value = false; return; }
        await router.replace({ query: analysisQuery({ ...location.value, subject }) });
      } catch (failure) { if (ticket === sequence && sameOwner()) error.value = liveErrorMessage(failure); }
      finally { if (ticket === sequence) loading.value = false; }
      return;
    }
    const invalid = scopeError(location.value);
    if (invalid) { data.value = null; loadedKey = ""; clearInspection(); error.value = invalid; loading.value = false; return; }
    const canonical = analysisQuery(location.value);
    if (["subject", "from", "to", "page", "pageSize", "knowledgeView", "knowledgePage", "knowledgeNode", "paperReturn", "paperTitle", "returnTo"].some(key => route.query[key] !== canonical[key])) {
      loading.value = false; error.value = "";
      try { await router.replace({ query: canonical }); if (ticket === sequence && sameOwner() && key === JSON.stringify(request.value)) await load(); }
      catch (failure) { if (ticket === sequence && sameOwner()) error.value = liveErrorMessage(failure); }
      return;
    }
    const abort = new AbortController(); controller = abort; const epoch = session.scopeEpoch;
    loading.value = true; error.value = "";
    try {
      const result = await api.analysis(currentStudent, filters, abort.signal);
      assertStudentAnalysis(result, currentStudent, filters);
      if (ticket !== sequence || epoch !== session.scopeEpoch || !sameOwner()) return;
      if (result.total && filters.page > Math.ceil(result.total / filters.pageSize)) { await navigate({ page: Math.ceil(result.total / filters.pageSize), taskId: undefined, answerId: undefined }); return; }
      data.value = result; loadedKey = key;
    } catch (failure) { if (ticket === sequence && epoch === session.scopeEpoch && sameOwner() && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure); }
    finally { if (ticket === sequence) loading.value = false; }
  }
  function navigate(change: Partial<StudentAnalysisLocation>) { return router.replace({ query: analysisQuery({ ...location.value, ...change }) }); }
  function switchStudent(id: string) {
    if (!sameOwner() || id === studentId.value || scopeError(location.value)) return;
    const { subject, from, to, pageSize, paperReturn, paperTitle, returnTo } = location.value;
    return router.push({
      path: `${studentListPath}/${id}`,
      query: analysisQuery({ subject, from, to, pageSize, page: 1, knowledgeView: "unit", knowledgePage: 1, paperReturn, paperTitle, returnTo }),
    });
  }
  function selectKnowledge(nodeId: string) {
    if (nodeId !== location.value.knowledgeNode && data.value?.knowledge.some(node => node.nodeId === nodeId)) return navigate({ knowledgeNode: nodeId });
  }
  async function search() {
    try {
      const next = { ...location.value, subject: form.subject.trim(), ...dateRange(form.fromDay, form.toDay), page: 1, knowledgeView: "unit" as const, knowledgePage: 1, knowledgeNode: undefined, taskId: undefined, answerId: undefined };
      const invalid = scopeError(next); if (invalid) { error.value = invalid; return false; }
      const previous = JSON.stringify(request.value); await router.replace({ query: analysisQuery(next) }); if (previous === JSON.stringify(analysisRequest(next))) await load();
      return true;
    } catch (failure) { error.value = liveErrorMessage(failure); return false; }
  }
  function page(page: number, pageSize = location.value.pageSize) { return navigate({ page, pageSize, taskId: undefined, answerId: undefined }); }
  function openSubmission(row: StudentLearningTask) { if (taskPageMatches.value && row.answerStatus === "submitted" && data.value?.items.some(item => item.taskId === row.taskId && item.taskStudentId === row.taskStudentId)) return navigate({ taskId: row.taskId, answerId: undefined }); }
  function closeInspector() { return navigate({ taskId: undefined, answerId: undefined }); }
  async function inspect() {
    const row = selection.value, context = data.value, currentStudent = studentId.value;
    inspectionController?.abort(); const abort = new AbortController(); inspectionController = abort; const ticket = ++inspectionSequence, epoch = session.scopeEpoch;
    answer.value = null; answerError.value = ""; answerLoading.value = false;
    if (!inspectorOpen.value) { clearInspection(); return; }
    if (!context || !sameOwner()) return;
    if (!taskPageMatches.value) return;
    if (!row) { submission.value = null; inspectionTask.value = null; inspectionKey = ""; answerError.value = "该答卷不在当前任务页，或尚未提交。请从任务明细重新选择。"; return; }
    const key = JSON.stringify([row.taskId, row.taskStudentId, context.asOf, epoch]); answerLoading.value = true;
    try {
      if (inspectionKey !== key || !inspectionTask.value || !submission.value) {
        submission.value = null; inspectionTask.value = null;
        const task = await tasks.get(row.taskId, abort.signal); assertTaskDetail(task, row.taskId, actorId);
        if (ticket !== inspectionSequence || epoch !== session.scopeEpoch || !sameOwner()) return;
        const result = await grading.submission(row.taskId, row.taskStudentId, abort.signal); assertSubmission(result, task, row.taskStudentId, row.student.classId);
        if (result.student.studentId !== currentStudent || Object.entries(row.student).some(([name, value]) => result.student[name as keyof typeof result.student] !== value) || result.fullScore !== row.fullScore || result.questionCount !== row.questionCount) invalidStudentAnalysis();
        if (ticket !== inspectionSequence || epoch !== session.scopeEpoch || !sameOwner()) return;
        inspectionTask.value = task; submission.value = result; inspectionKey = key;
      }
      const answers = submission.value!.answers;
      const expectedId = location.value.answerId ?? (answers.find(isReviewLoss) ?? answers[0])?.answerId;
      if (!expectedId || !submission.value!.answers.some(item => item.answerId === expectedId)) { answerError.value = "该答案不属于当前学生的这份答卷，请从题号重新选择。"; return; }
      if (!location.value.answerId) { await navigate({ answerId: expectedId }); return; }
      const value = await grading.answer(row.taskId, expectedId, abort.signal, true);
      const original = submission.value!.answers.find(item => item.answerId === expectedId)!;
      assertTeacherAnswer(value, inspectionTask.value!, { answerId: expectedId, taskStudentId: row.taskStudentId, paperItemId: original.paperItemId, classId: row.student.classId, includeExplanation: true });
      if (value.student.studentId !== currentStudent || Object.entries(row.student).some(([name, item]) => value.student[name as keyof typeof value.student] !== item)) invalidStudentAnalysis();
      if (ticket === inspectionSequence && epoch === session.scopeEpoch && sameOwner()) answer.value = value;
    } catch (failure) { if (ticket === inspectionSequence && epoch === session.scopeEpoch && sameOwner() && !abort.signal.aborted && !(failure instanceof StaleSessionError)) answerError.value = liveErrorMessage(failure); }
    finally { if (ticket === inspectionSequence) answerLoading.value = false; }
  }
  function chooseAnswer(answerId: string) { if (submission.value?.answers.some(answer => answer.answerId === answerId)) return navigate({ answerId }); }
  function gradingTarget() {
    const row = selection.value, current = answer.value;
    if (!row || !current) return null;
    const target = router.resolve({ path: route.path, query: analysisQuery({ ...location.value, taskId: row.taskId, answerId: current.answerId }) }).fullPath;
    return { path: `/live/teacher/tasks/${row.taskId}/grading`, query: { mode: "student", reviewStatus: "all", classId: row.student.classId, taskStudentId: row.taskStudentId, paperItemId: current.paperItemId, answerId: current.answerId, studentAnalysisReturn: target, ...(location.value.returnTo ? { returnTo: location.value.returnTo } : {}) } };
  }
  watch(() => JSON.stringify([session.principalKey, session.workspaceEpoch]), () => { if (session.principalKey !== owner || session.workspaceEpoch !== workspace) clear(); });
  watch(studentId, clear, { flush: "sync" });
  watch(() => JSON.stringify([studentId.value, request.value, session.scopeEpoch, session.checking, session.error]), load, { immediate: true });
  watch(() => JSON.stringify([location.value.taskId, location.value.answerId, taskPageMatches.value, data.value?.asOf, session.scopeEpoch, session.checking, session.error]), inspect);
  onScopeDispose(() => { alive = false; clear(); });
  return { studentId, location, form, data, loading, error, load, search, page, navigate, switchStudent, selectKnowledge, listTarget, paperReturn, paperTitle, contextualReturn, trend, reviewFocus, reviewLossPoints, taskPageMatches, knowledgeNode, inspectorOpen, selection, submission, answer, answerLoading, answerError, inspect, openSubmission, closeInspector, chooseAnswer, gradingTarget };
}
