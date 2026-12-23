import { computed, onUnmounted, reactive, ref, shallowRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useLiveSession } from "../session";
import { StaleSessionError, liveErrorMessage } from "../http";
import { validSchoolYear } from "../class-filters";
import { defaultGradeChoice, explicitGradeChoice, gradeChoiceQuery, gradeChoiceValue, loadTaughtScope, type GradeChoice } from "../taught-scope";
import { useTaskApi } from "./api";
import { assertTaskPage, taskFilters, toQuery } from "./model";
import { useTaskClock } from "./timing";
import type { TaskPage } from "./types";
export function useTaskList() {
  const route = useRoute(), router = useRouter(), session = useLiveSession(), api = useTaskApi();
  const filters = computed(() => taskFilters(route.query));
  const form = reactive({ keyword: "", status: "", subject: "", schoolYear: "", gradeChoice: "" as GradeChoice, classId: "", from: "", to: "", owner: "all" as "all" | "mine" });
  const data = shallowRef<TaskPage | null>(null), loading = ref(false), error = ref("");
  const taughtGrades = ref<number[]>([]);
  let sequence = 0, controller: AbortController | undefined, workspaceKey = "", defaultsKey = "";
  const clock = useTaskClock(() => data.value?.items.flatMap(task => [task.opensAt, task.closesAt].filter((value): value is string => value !== null)) ?? [], load);
  watch(filters, (f) => Object.assign(form, { keyword: f.keyword, status: f.status === "all" ? "" : f.status ?? "", subject: f.subject ?? "", schoolYear: f.schoolYear ?? "", gradeChoice: gradeChoiceValue(f), classId: f.classId ?? "", from: f.from ?? "", to: f.to ?? "", owner: f.owner ?? "all" }), { immediate: true });
  const classes = computed(() => [...new Map(data.value?.items.flatMap((t) => t.classes).map((c) => [c.classId, c]) ?? []).values()]);
  async function ensureTaught() {
    try { taughtGrades.value = (await loadTaughtScope()).grades; }
    catch { taughtGrades.value = []; }
  }
  async function applyDefaults() {
    if (!session.user || session.checking || session.error) return false;
    const needStatus = route.query.status === undefined;
    const needGrade = !explicitGradeChoice(route.query);
    if (!needStatus && !needGrade) { void ensureTaught(); return false; }
    await ensureTaught();
    const stillNeedStatus = route.query.status === undefined;
    const stillNeedGrade = !explicitGradeChoice(route.query);
    if (!stillNeedStatus && !stillNeedGrade) return false;
    const query = { ...toQuery(filters.value), ...(stillNeedStatus ? { status: "active" } : {}), ...(stillNeedGrade ? Object.fromEntries(Object.entries(defaultGradeChoice(taughtGrades.value)).map(([name, value]) => [name, String(value)])) : {}) };
    const key = JSON.stringify([session.user.id, query]);
    if (defaultsKey === key) return false;
    defaultsKey = key;
    await router.replace({ query });
    return true;
  }
  async function load() {
    if (!session.user || session.checking || session.error) return;
    if (await applyDefaults()) return;
    controller?.abort(); const abort = new AbortController(); controller = abort; const ticket = ++sequence;
    const key = JSON.stringify([session.user.id, filters.value]);
    if (workspaceKey !== key) { data.value = null; workspaceKey = key; }
    loading.value = true; error.value = "";
    try { const result = await api.list(filters.value, abort.signal); assertTaskPage(result, filters.value); if (ticket !== sequence) return; data.value = result; clock.sync(result.serverNow); if (!result.items.length && result.total > 0 && filters.value.page > Math.ceil(result.total / filters.value.pageSize)) void router.replace({ query: toQuery({ ...filters.value, page: Math.ceil(result.total / filters.value.pageSize) }) }); }
    catch (failure) { if (ticket === sequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure); }
    finally { if (ticket === sequence) loading.value = false; }
  }
  async function search() {
    if (form.schoolYear && !validSchoolYear(form.schoolYear)) { error.value = "学年须为连续的两个年份，例如2026-2027。"; return; }
    if (form.from && form.to && Date.parse(form.from) >= Date.parse(form.to)) { error.value = "发布时间结束范围须晚于开始范围。"; return; }
    const query = toQuery(taskFilters({ keyword: form.keyword, status: form.status || "all", subject: form.subject, schoolYear: form.schoolYear, classId: form.classId, from: form.from, to: form.to, owner: form.owner, page: "1", pageSize: String(filters.value.pageSize), ...gradeChoiceQuery(form.gradeChoice || ""), gradeLevel: typeof form.gradeChoice === "number" ? String(form.gradeChoice) : "" }));
    const previous = route.fullPath; await router.replace({ query }); if (previous === route.fullPath) await load();
  }
  function page(page: number, pageSize = filters.value.pageSize) { return router.replace({ query: toQuery({ ...filters.value, page, pageSize }) }); }
  watch(() => JSON.stringify([filters.value, session.user?.id, session.scopeEpoch, route.query.status, route.query.gradeScope, route.query.gradeLevel]), load, { immediate: true });
  onUnmounted(() => { sequence++; controller?.abort(); });
  return { filters, form, data, classes, taughtGrades, availability: clock.availability, loading, error, load, search, page };
}
