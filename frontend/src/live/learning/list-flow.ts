import { computed, onScopeDispose, reactive, ref, shallowRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useLiveSession } from "../session";
import { liveErrorMessage, StaleSessionError } from "../http";
import { validSchoolYear } from "../class-filters";
import { defaultGradeChoice, explicitGradeChoice, gradeChoiceQuery, gradeChoiceValue, loadTaughtScope, type GradeChoice } from "../taught-scope";
import { useTaskApi } from "../tasks/api";
import { assertTaskPage, invalidTask, taskFilters, timeToken, toQuery } from "../tasks/model";
import { useTaskClock } from "../tasks/timing";
import type { TaskPage, TaskSummary } from "../tasks/types";
import { withReturnTo } from "../navigation/return-to";
import { learningGeneration, rememberLearningQuery } from "./memory";

export function useLearningTaskList() {
  const route = useRoute(), router = useRouter(), session = useLiveSession(), api = useTaskApi();
  const owner = session.principalKey, actorId = session.user?.id, generation = learningGeneration();
  const filters = computed(() => taskFilters(route.query));
  const form = reactive({ keyword: "", status: "", subject: "", schoolYear: "", gradeChoice: "" as GradeChoice, classId: "", from: "", to: "" });
  const data = shallowRef<TaskPage | null>(null), loading = ref(false), error = ref("");
  const taughtGrades = ref<number[]>([]);
  let alive = true, sequence = 0, loadedKey = "", formKey = "", defaultsKey = "", controller: AbortController | undefined;
  const clock = useTaskClock(() => data.value?.items.flatMap(task => [task.opensAt, task.closesAt].filter((value): value is string => value !== null)) ?? [], load);
  const classes = computed(() => [...new Map(data.value?.items.flatMap(task => task.classes).map(group => [group.classId, group]) ?? []).values()]);
  const sameOwner = () => alive && !!owner && session.principalKey === owner && session.user?.id === actorId && session.user?.role === "teacher" && !session.checking && !session.error && generation === learningGeneration();

  watch(filters, value => {
    const key = JSON.stringify({ ...value, page: undefined, pageSize: undefined });
    if (key === formKey) return;
    formKey = key;
    Object.assign(form, { keyword: value.keyword, status: value.status === "all" ? "" : value.status ?? "", subject: value.subject ?? "", schoolYear: value.schoolYear ?? "", gradeChoice: gradeChoiceValue(value), classId: value.classId ?? "", from: value.from ?? "", to: value.to ?? "" });
  }, { immediate: true });

  async function ensureTaught() {
    try { taughtGrades.value = (await loadTaughtScope()).grades; }
    catch { taughtGrades.value = []; }
  }
  async function applyDefaults() {
    if (!sameOwner()) return false;
    if (explicitGradeChoice(route.query)) { void ensureTaught(); return false; }
    await ensureTaught();
    if (!sameOwner()) return true;
    if (explicitGradeChoice(route.query)) return false;
    const query = { ...toQuery(filters.value), ...Object.fromEntries(Object.entries(defaultGradeChoice(taughtGrades.value)).map(([name, value]) => [name, String(value)])) };
    const key = JSON.stringify([owner, query]);
    if (defaultsKey === key) return false;
    defaultsKey = key;
    await router.replace({ query });
    return true;
  }
  async function load() {
    if (!sameOwner()) return;
    if (await applyDefaults()) return;
    const applied = { ...filters.value }, key = JSON.stringify(applied), epoch = session.scopeEpoch;
    controller?.abort(); const abort = new AbortController(); controller = abort; const ticket = ++sequence;
    if (key !== loadedKey) data.value = null;
    loading.value = true; error.value = "";
    try {
      const result = await api.list(applied, abort.signal); assertTaskPage(result, applied);
      if (applied.classId && result.items.some(task => !task.classes.some(group => group.classId === applied.classId))) invalidTask();
      if (ticket !== sequence || epoch !== session.scopeEpoch || !sameOwner()) return;
      if (result.total && applied.page > Math.ceil(result.total / applied.pageSize)) {
        await router.replace({ query: toQuery({ ...applied, page: Math.ceil(result.total / applied.pageSize) }) }); return;
      }
      data.value = result; loadedKey = key; clock.sync(result.serverNow);
      rememberLearningQuery(owner, applied, generation);
    } catch (failure) {
      if (ticket === sequence && sameOwner() && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure);
    } finally { if (ticket === sequence) loading.value = false; }
  }
  async function search() {
    if (form.schoolYear && !validSchoolYear(form.schoolYear)) { error.value = "学年须为连续的两个年份，例如2026-2027。"; return; }
    if ([form.from, form.to].some(value => value && !timeToken(value))) { error.value = "请选择有效的发布时间。"; return; }
    if (form.from && form.to && Date.parse(form.from) >= Date.parse(form.to)) { error.value = "发布时间结束范围须晚于开始范围。"; return; }
    const next = taskFilters({ keyword: form.keyword, status: form.status || "", subject: form.subject, schoolYear: form.schoolYear, classId: form.classId, from: form.from, to: form.to, page: "1", pageSize: String(filters.value.pageSize), ...gradeChoiceQuery(form.gradeChoice || ""), gradeLevel: typeof form.gradeChoice === "number" ? String(form.gradeChoice) : "" });
    const previous = JSON.stringify(filters.value);
    await router.replace({ query: toQuery(next) });
    if (previous === JSON.stringify(next)) await load();
  }
  function page(nextPage: number, pageSize = filters.value.pageSize) { return router.replace({ query: toQuery({ ...filters.value, page: nextPage, pageSize }) }); }
  function analysisTarget(task: TaskSummary) {
    return withReturnTo({ path: `/live/teacher/tasks/${task.taskId}/analysis`, query: { ...(filters.value.classId ? { classId: filters.value.classId } : {}) } }, route);
  }
  function clear() { sequence++; controller?.abort(); data.value = null; error.value = ""; loading.value = false; loadedKey = ""; }
  watch(() => session.principalKey, next => { if (next !== owner) clear(); });
  watch(() => JSON.stringify([filters.value, session.principalKey, session.scopeEpoch, session.checking, session.error, route.query.gradeScope, route.query.gradeLevel]), load, { immediate: true });
  onScopeDispose(() => { alive = false; clear(); });
  return { filters, form, data, classes, taughtGrades, loading, error, availability: clock.availability, load, search, page, analysisTarget };
}
