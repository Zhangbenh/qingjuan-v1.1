import { ref, computed, watch, onBeforeUnmount, type Ref } from "vue";
import { api, subscribeChanges } from "../../data/api";
import type { GradeEntry, Task, Classroom } from "../../domain/types";
export const entryKey = (entry: GradeEntry) =>
  `${entry.attempt.id}:${entry.question.id}`;
type Decision = () => Promise<"save" | "discard" | "cancel">;
export function useGrading(
  taskId: Ref<string>,
  classId: Ref<string>,
  preferred: () => { attemptId: string; questionId: string },
) {
  const entries = ref<GradeEntry[]>([]),
    task = ref<Task>(),
    classes = ref<Classroom[]>([]),
    currentKey = ref(""),
    loading = ref(true),
    switching = ref(true),
    saving = ref(false),
    dirty = ref(false),
    error = ref(""),
    draftLabel = ref(""),
    score = ref<number | null>(null),
    comment = ref("");
  let loadVersion = 0,
    disposed = false,
    timer: ReturnType<typeof setTimeout> | undefined,
    draftFlight: Promise<unknown> = Promise.resolve();
  const current = computed(() =>
    entries.value.find((e) => entryKey(e) === currentKey.value),
  );
  function hydrate(entry?: GradeEntry) {
    score.value = entry?.draft
      ? entry.draft.score
      : (entry?.grade?.score ?? null);
    comment.value = entry?.draft?.comment ?? entry?.grade?.comment ?? "";
    dirty.value = !!entry?.draft;
    draftLabel.value = entry?.draft
      ? "已恢复未确认的评分草稿"
      : entry?.grade
        ? "已保存至本机演示"
        : "等待评分";
  }
  function choose(query = preferred()) {
    return (
      entries.value.find(
        (e) =>
          e.attempt.id === query.attemptId &&
          e.question.id === query.questionId,
      ) ||
      entries.value.find((e) => e.attempt.id === query.attemptId && !e.grade) ||
      entries.value.find((e) => e.attempt.id === query.attemptId) ||
      entries.value.find(
        (e) => e.question.id === query.questionId && !e.grade,
      ) ||
      entries.value.find((e) => !e.grade) ||
      entries.value[0]
    );
  }
  async function load() {
    const version = ++loadVersion;
    loading.value = true;
    try {
      const [nextTask, nextEntries, nextClasses] = await Promise.all([
        api.getTask(taskId.value),
        api.getGradeEntries(taskId.value, classId.value || undefined),
        api.listClasses(),
      ]);
      if (disposed || version !== loadVersion) return;
      task.value = nextTask;
      classes.value = nextClasses;
      entries.value = nextEntries;
      if (!dirty.value && !saving.value) {
        const next =
          entries.value.find((e) => entryKey(e) === currentKey.value) ||
          choose();
        currentKey.value = next ? entryKey(next) : "";
        hydrate(next);
      }
    } catch (reason) {
      if (version === loadVersion)
        error.value =
          reason instanceof Error ? reason.message : "读取阅卷队列失败";
    } finally {
      if (version === loadVersion) {
        loading.value = false;
        switching.value = false;
      }
    }
  }
  function syncSelection() {
    if (dirty.value || saving.value) return;
    const next = choose();
    currentKey.value = next ? entryKey(next) : "";
    hydrate(next);
  }
  function queueDraft() {
    if (!current.value) return;
    clearTimeout(timer);
    dirty.value = true;
    draftLabel.value = "评分有修改，正在保留草稿…";
    const key = currentKey.value;
    const target = {
      attemptId: current.value.attempt.id,
      questionId: current.value.question.id,
      score: score.value,
      comment: comment.value,
    };
    timer = setTimeout(() => {
      draftFlight = draftFlight
        .catch(() => undefined)
        .then(() => api.saveGradeDraft(target))
        .then(() => {
          if (currentKey.value === key && dirty.value)
            draftLabel.value = "草稿已保留，尚未确认评分";
        })
        .catch((reason) => {
          if (currentKey.value === key) {
            draftLabel.value = "草稿保留失败，输入仍在当前页面";
            error.value =
              reason instanceof Error ? reason.message : "草稿保存失败";
          }
        });
    }, 600);
  }
  function editScore(value: number | undefined) {
    if (switching.value || saving.value) return;
    score.value = value ?? null;
    queueDraft();
  }
  function editComment(value: string) {
    if (switching.value || saving.value) return;
    comment.value = value;
    queueDraft();
  }
  async function save() {
    if (!current.value || saving.value || switching.value) return false;
    const entry = current.value;
    if (score.value === null) {
      error.value = "请先填写得分，再确认保存。";
      return false;
    }
    const input = {
      attemptId: entry.attempt.id,
      questionId: entry.question.id,
      score: score.value,
      comment: comment.value,
    };
    clearTimeout(timer);
    saving.value = true;
    error.value = "";
    try {
      await draftFlight;
      await api.saveGrade(input);
      dirty.value = false;
      draftLabel.value = "已保存至本机演示";
      await load();
      hydrate(current.value);
      return true;
    } catch (reason) {
      error.value =
        reason instanceof Error ? reason.message : "保存失败，请重试";
      return false;
    } finally {
      saving.value = false;
    }
  }
  async function discard() {
    if (!current.value) return;
    clearTimeout(timer);
    await draftFlight;
    try {
      await api.discardGradeDraft(
        current.value.attempt.id,
        current.value.question.id,
      );
      dirty.value = false;
      await load();
      hydrate(current.value);
    } catch (reason) {
      error.value = reason instanceof Error ? reason.message : "放弃修改失败";
      throw reason;
    }
  }
  async function guard(decide: Decision) {
    if (saving.value) return false;
    if (!dirty.value) return true;
    const action = await decide();
    if (action === "cancel") return false;
    if (action === "save") return save();
    try {
      await discard();
      return true;
    } catch {
      return false;
    }
  }
  async function select(entry: GradeEntry, decide: Decision) {
    if (switching.value || saving.value) return false;
    if (entryKey(entry) === currentKey.value) return true;
    if (!(await guard(decide))) return false;
    currentKey.value = entryKey(entry);
    hydrate(entries.value.find((e) => entryKey(e) === currentKey.value));
    error.value = "";
    return true;
  }
  watch(
    [taskId, classId],
    () => {
      if (!dirty.value) {
        currentKey.value = "";
        switching.value = true;
        void load();
      }
    },
    { immediate: true },
  );
  const unsubscribe = subscribeChanges(() => {
    void load();
  });
  const beforeUnload = (event: BeforeUnloadEvent) => {
    if (dirty.value) {
      event.preventDefault();
      event.returnValue = "";
    }
  };
  window.addEventListener("beforeunload", beforeUnload);
  onBeforeUnmount(() => {
    disposed = true;
    loadVersion++;
    clearTimeout(timer);
    unsubscribe();
    window.removeEventListener("beforeunload", beforeUnload);
  });
  return {
    entries,
    task,
    classes,
    currentKey,
    current,
    loading,
    switching,
    saving,
    dirty,
    error,
    score,
    comment,
    draftLabel,
    load,
    syncSelection,
    editScore,
    editComment,
    save,
    select,
    guard,
  };
}
