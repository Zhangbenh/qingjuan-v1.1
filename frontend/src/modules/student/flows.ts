import { computed, onBeforeUnmount, ref, watch, type Ref } from "vue";
import { api, subscribeChanges } from "../../data/api";
import {
  blankAnswer,
  isAnswered,
  type Answer,
  type Attempt,
  type StudentTask,
  type StudentQuestion,
} from "../../domain/types";

export function isComplete(
  question: StudentQuestion,
  answer: Answer | undefined,
) {
  if (question.type === "blank")
    return (
      Array.isArray(answer) &&
      answer.length === question.blanks &&
      answer.every((value) => value.trim() !== "")
    );
  return isAnswered(answer);
}

export function formatStudentTime(value?: string) {
  if (!value) return "—";
  return new Date(value).toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}
export function taskProgress(task: StudentTask) {
  if (task.attempt?.status === "submitted")
    return { label: "已提交", tone: "success" as const };
  if (task.status === "closed")
    return { label: "已结束", tone: "info" as const };
  if (task.attempt) return { label: "答题中", tone: "warning" as const };
  return { label: "未开始", tone: "" as const };
}
const messageOf = (reason: unknown) =>
  reason instanceof Error ? reason.message : "读取失败，请重试";
const cloneAnswers = (value: Record<string, Answer>): Record<string, Answer> =>
  JSON.parse(JSON.stringify(value));

export function useStudentTasks(studentId: Ref<string>) {
  const tasks = ref<StudentTask[]>([]);
  const loading = ref(true);
  const error = ref("");
  let token = 0;
  async function load() {
    const current = ++token;
    loading.value = true;
    error.value = "";
    try {
      const result = await api.listStudentTasks(studentId.value);
      if (current === token) tasks.value = result;
    } catch (reason) {
      if (current === token) error.value = messageOf(reason);
    } finally {
      if (current === token) loading.value = false;
    }
  }
  watch(studentId, load, { immediate: true });
  const unsubscribe = subscribeChanges(() => {
    void load();
  });
  onBeforeUnmount(() => {
    token++;
    unsubscribe();
  });
  return { tasks, loading, error, load };
}

export function useStudentTask(taskId: Ref<string>, studentId: Ref<string>) {
  const task = ref<StudentTask>();
  const loading = ref(true);
  const busy = ref(false);
  const error = ref("");
  let token = 0;
  async function load() {
    const current = ++token;
    loading.value = true;
    error.value = "";
    try {
      const value = await api.getStudentTask(taskId.value, studentId.value);
      if (current === token) task.value = value;
    } catch (reason) {
      if (current === token) error.value = messageOf(reason);
    } finally {
      if (current === token) loading.value = false;
    }
  }
  async function start() {
    busy.value = true;
    error.value = "";
    try {
      const result = await api.startAttempt(taskId.value, studentId.value);
      if (task.value) task.value.attempt = result;
      return result;
    } catch (reason) {
      error.value = messageOf(reason);
      return undefined;
    } finally {
      busy.value = false;
    }
  }
  watch([taskId, studentId], load, { immediate: true });
  const unsubscribe = subscribeChanges(() => {
    if (!busy.value) void load();
  });
  onBeforeUnmount(() => {
    token++;
    unsubscribe();
  });
  return { task, loading, busy, error, load, start };
}

/** Serialises writes, and only advances the saved revision after durable API acknowledgement. */
export function useAnswerSession(taskId: Ref<string>, studentId: Ref<string>) {
  const task = ref<StudentTask>();
  const answers = ref<Record<string, Answer>>({});
  const loading = ref(true);
  const error = ref("");
  const saveError = ref("");
  const saving = ref(false);
  const submitting = ref(false);
  const revision = ref(0);
  const savedRevision = ref(0);
  const savedAt = ref("");
  let timer: ReturnType<typeof setTimeout> | undefined;
  let inFlight: Promise<boolean> | undefined;
  let loadToken = 0;
  let disposed = false;
  const dirty = computed(() => revision.value !== savedRevision.value);
  const submitted = computed(() => task.value?.attempt?.status === "submitted");
  const closed = computed(() => task.value?.status === "closed");
  const readOnly = computed(
    () => closed.value || submitted.value || submitting.value,
  );
  const answeredCount = computed(
    () =>
      task.value?.questions.filter((q) => isComplete(q, answers.value[q.id]))
        .length ?? 0,
  );
  const unanswered = computed(
    () =>
      task.value?.questions.filter(
        (q) => !isComplete(q, answers.value[q.id]),
      ) ?? [],
  );
  const saveLabel = computed(() =>
    saving.value
      ? "保存中…"
      : saveError.value
        ? "保存失败，答案仍在当前页面"
        : dirty.value
          ? "有修改，等待保存"
          : savedAt.value
            ? "已保存至本机演示"
            : "尚未作答",
  );

  function clearTimer() {
    if (timer) {
      clearTimeout(timer);
      timer = undefined;
    }
  }
  async function load() {
    const token = ++loadToken;
    clearTimer();
    loading.value = true;
    error.value = "";
    saveError.value = "";
    try {
      let value = await api.getStudentTask(taskId.value, studentId.value);
      if (!value.attempt && value.status === "open") {
        const attempt = await api.startAttempt(taskId.value, studentId.value);
        value = { ...value, attempt };
      }
      if (token !== loadToken || disposed) return;
      task.value = value;
      answers.value = cloneAnswers(value.attempt?.answers ?? {});
      for (const question of value.questions)
        if (!(question.id in answers.value))
          answers.value[question.id] = blankAnswer(question);
      revision.value = 0;
      savedRevision.value = 0;
      savedAt.value = value.attempt?.savedAt ?? "";
    } catch (reason) {
      if (token === loadToken) error.value = messageOf(reason);
    } finally {
      if (token === loadToken) loading.value = false;
    }
  }
  function updateAnswer(questionId: string, value: Answer) {
    if (readOnly.value) return;
    if (JSON.stringify(answers.value[questionId]) === JSON.stringify(value))
      return;
    answers.value[questionId] = Array.isArray(value) ? [...value] : value;
    revision.value++;
    saveError.value = "";
    clearTimer();
    timer = setTimeout(() => {
      void flush();
    }, 1000);
  }
  async function flush(): Promise<boolean> {
    clearTimer();
    if (inFlight) {
      const ok = await inFlight;
      if (!ok) return false;
      if (dirty.value) return flush();
      return true;
    }
    if (!dirty.value) return true;
    if (closed.value || submitted.value) {
      saveError.value = closed.value
        ? "任务已结束，当前未保存修改仍保留在此页面；此前已保存的草稿仍在本机。"
        : "试卷已提交，不能修改答案。";
      return false;
    }
    const targetTask = taskId.value;
    const targetStudent = studentId.value;
    saving.value = true;
    saveError.value = "";
    const operation = (async () => {
      try {
        while (dirty.value) {
          const writingRevision = revision.value;
          const snapshot = cloneAnswers(answers.value);
          const result = await api.saveAnswers(
            targetTask,
            targetStudent,
            snapshot,
          );
          if (
            disposed ||
            targetTask !== taskId.value ||
            targetStudent !== studentId.value
          )
            return true;
          savedRevision.value = writingRevision;
          savedAt.value = result.savedAt;
          if (task.value) task.value.attempt = result;
        }
        return true;
      } catch (reason) {
        saveError.value = messageOf(reason);
        return false;
      } finally {
        saving.value = false;
        inFlight = undefined;
      }
    })();
    inFlight = operation;
    return operation;
  }
  async function submit(): Promise<Attempt | undefined> {
    if (submitting.value) return undefined;
    submitting.value = true;
    saveError.value = "";
    try {
      if (!(await flush())) return undefined;
      const attempt = await api.submitAttempt(taskId.value, studentId.value);
      if (task.value) task.value.attempt = attempt;
      return attempt;
    } catch (reason) {
      saveError.value = messageOf(reason);
      return undefined;
    } finally {
      submitting.value = false;
    }
  }
  async function refreshStatus() {
    if (loading.value || disposed || !task.value) return;
    const targetTask = taskId.value;
    const targetStudent = studentId.value;
    try {
      const latest = await api.getStudentTask(targetTask, targetStudent);
      if (
        disposed ||
        targetTask !== taskId.value ||
        targetStudent !== studentId.value
      )
        return;
      task.value = latest;
      if (!dirty.value && !saving.value && latest.attempt) {
        answers.value = cloneAnswers(latest.attempt.answers);
        for (const q of latest.questions)
          if (!(q.id in answers.value)) answers.value[q.id] = blankAnswer(q);
        savedAt.value = latest.attempt.savedAt;
      }
    } catch {
      /* A transient refresh must not replace an active answer or its save error. */
    }
  }
  watch([taskId, studentId], load, { immediate: true });
  const unsubscribe = subscribeChanges(() => {
    void refreshStatus();
  });
  const handleFocus = () => {
    void refreshStatus();
  };
  const beforeUnload = (event: BeforeUnloadEvent) => {
    if (dirty.value || saving.value) {
      event.preventDefault();
      event.returnValue = "";
    }
  };
  window.addEventListener("focus", handleFocus);
  window.addEventListener("beforeunload", beforeUnload);
  onBeforeUnmount(() => {
    disposed = true;
    loadToken++;
    clearTimer();
    unsubscribe();
    window.removeEventListener("focus", handleFocus);
    window.removeEventListener("beforeunload", beforeUnload);
  });
  return {
    task,
    answers,
    loading,
    error,
    saveError,
    saving,
    submitting,
    dirty,
    savedAt,
    submitted,
    closed,
    readOnly,
    answeredCount,
    unanswered,
    saveLabel,
    updateAnswer,
    flush,
    submit,
    load,
  };
}
