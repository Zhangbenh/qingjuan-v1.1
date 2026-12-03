import { computed, onScopeDispose, ref, shallowRef, watch } from "vue";
import { useGradingApi } from "../../grading/api";
import { assertTeacherAnswer } from "../../grading/model";
import type { TeacherAnswer } from "../../grading/types";
import { liveErrorMessage, StaleSessionError } from "../../http";
import { useLiveSession } from "../../session";
import { useTaskApi } from "../../tasks/api";
import { assertTaskDetail } from "../../tasks/model";
import type { TaskDetail } from "../../tasks/types";
import { useStudentLearningApi } from "./api";
import { assertPointAnswerPage, invalidStudentAnalysis } from "./model";
import type { StudentPointAnswer, StudentPointAnswerFilters, StudentPointAnswerTarget } from "./types";

const pageSize = 30;

export function usePointAnswerFlow(target: () => StudentPointAnswerTarget | null, close: () => void) {
  const session = useLiveSession();
  const api = useStudentLearningApi();
  const grading = useGradingApi();
  const tasks = useTaskApi();
  const history = ref(false);
  const items = shallowRef<StudentPointAnswer[]>([]);
  const total = ref<number>();
  const page = ref(0);
  const listLoading = ref(false);
  const listError = ref("");
  const answer = shallowRef<(TeacherAnswer & { explanation?: string }) | null>(null);
  const selected = shallowRef<StudentPointAnswer>();
  const answerLoading = ref(false);
  const answerError = ref("");
  let listRequest: AbortController | undefined;
  let answerRequest: AbortController | undefined;
  let cachedTask: TaskDetail | undefined;
  let revision: string | undefined;

  const groups = computed(() => {
    const groups = new Map<string, { task: StudentPointAnswer; rows: StudentPointAnswer[] }>();
    for (const row of items.value) {
      const group = groups.get(row.taskId);
      if (group) group.rows.push(row);
      else groups.set(row.taskId, { task: row, rows: [row] });
    }
    return Array.from(groups.values());
  });
  const hasMore = computed(() => total.value !== undefined && page.value * pageSize < total.value);
  const canRead = () => !!target() && session.user?.role === "teacher" && !session.checking && !session.error;
  const mayReport = (failure: unknown, request: AbortController) =>
    !request.signal.aborted && !(failure instanceof StaleSessionError) && canRead();

  function clear() {
    listRequest?.abort();
    answerRequest?.abort();
    listRequest = answerRequest = undefined;
    cachedTask = undefined;
    revision = undefined;
    items.value = [];
    total.value = undefined;
    page.value = 0;
    listLoading.value = false;
    listError.value = "";
    selected.value = undefined;
    answer.value = null;
    answerLoading.value = false;
    answerError.value = "";
  }

  async function loadMore() {
    const current = target();
    if (!current || !canRead() || listLoading.value) return;
    const request = new AbortController();
    listRequest = request;
    const allTime = current.mode === "all" && history.value;
    const filters: StudentPointAnswerFilters = {
      subject: current.subject,
      mode: current.mode,
      ...(!allTime ? { from: current.from, to: current.to } : {}),
      page: page.value + 1,
      pageSize,
    };
    listLoading.value = true;
    listError.value = "";
    try {
      const result = await api.pointAnswers(current.studentId, current.pointId, filters, request.signal);
      assertPointAnswerPage(result, filters);
      if (listRequest !== request || !canRead()) return;
      if (revision !== undefined && revision !== result.revision) {
        // Scores can move records out of a loss list between two page requests.
        clear();
        void loadMore();
        return;
      }
      revision = result.revision;
      items.value = [...items.value, ...result.items];
      total.value = result.total;
      page.value = result.page;
      if (!selected.value && items.value.length) void choose(items.value[0]!);
    } catch (failure) {
      if (listRequest === request && mayReport(failure, request)) listError.value = liveErrorMessage(failure);
    } finally {
      if (listRequest === request) listLoading.value = false;
    }
  }

  async function choose(row: StudentPointAnswer) {
    const current = target(), actorId = session.user?.id;
    if (!current || !actorId || !canRead() || !items.value.includes(row)) return;
    answerRequest?.abort();
    const request = new AbortController();
    answerRequest = request;
    selected.value = row;
    answer.value = null;
    answerLoading.value = true;
    answerError.value = "";
    try {
      const [task, result] = await Promise.all([
        cachedTask?.taskId === row.taskId ? cachedTask : tasks.get(row.taskId, request.signal),
        grading.answer(row.taskId, row.answerId, request.signal, true),
      ]);
      assertTaskDetail(task, row.taskId, actorId);
      assertTeacherAnswer(result, task, {
        answerId: row.answerId,
        taskStudentId: row.taskStudentId,
        paperItemId: row.paperItemId,
        includeExplanation: true,
      });
      if (result.student.studentId !== current.studentId || task.subject !== current.subject ||
          result.order !== row.order || result.fullScore !== row.fullScore ||
          !result.question.knowledgePointIds.includes(current.pointId)) invalidStudentAnalysis();
      if (answerRequest === request && canRead()) {
        cachedTask = task;
        answer.value = result;
      }
    } catch (failure) {
      if (answerRequest === request && mayReport(failure, request)) answerError.value = liveErrorMessage(failure);
    } finally {
      if (answerRequest === request) answerLoading.value = false;
    }
  }

  function setHistory(value: boolean) {
    if (history.value === value) return;
    history.value = value;
    clear();
    void loadMore();
  }

  function retryAnswer() {
    if (selected.value) void choose(selected.value);
  }

  watch(target, current => {
    history.value = false;
    clear();
    if (current) void loadMore();
  }, { immediate: true, flush: "sync" });
  watch(() => [session.principalKey, session.workspaceEpoch], () => {
    clear();
    if (target()) close();
  }, { flush: "sync" });
  watch(() => [session.scopeEpoch, session.checking, session.error], () => {
    clear();
    if (canRead()) void loadMore();
  });
  onScopeDispose(clear);

  return {
    history, items, groups, total, listLoading, listError, hasMore, answer, selected, answerLoading,
    answerError, setHistory, loadMore, choose, retryAnswer,
  };
}
