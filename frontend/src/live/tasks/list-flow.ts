import { computed, onUnmounted, reactive, ref, shallowRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useLiveSession } from "../session";
import { StaleSessionError, liveErrorMessage } from "../http";
import { validSchoolYear } from "../class-filters";
import { useTaskApi } from "./api";
import { assertTaskPage, taskFilters, toQuery } from "./model";
import { useTaskClock } from "./timing";
import type { TaskPage } from "./types";
export function useTaskList() {
  const route = useRoute(), router = useRouter(), session = useLiveSession(), api = useTaskApi();
  const filters = computed(() => taskFilters(route.query));
  const form = reactive({ keyword: "", status: "", subject: "", schoolYear: "", gradeLevel: undefined as number | undefined, classId: "", from: "", to: "", owner: "all" as "all" | "mine" });
  const data = shallowRef<TaskPage | null>(null), loading = ref(false), error = ref("");
  let sequence = 0, controller: AbortController | undefined, workspaceKey = "";
  const clock = useTaskClock(() => data.value?.items.flatMap(task => [task.opensAt, task.closesAt].filter((value): value is string => value !== null)) ?? [], load);
  watch(filters, (f) => Object.assign(form, { keyword: f.keyword, status: f.status ?? "", subject: f.subject ?? "", schoolYear: f.schoolYear ?? "", gradeLevel: f.gradeLevel, classId: f.classId ?? "", from: f.from ?? "", to: f.to ?? "", owner: f.owner ?? "all" }), { immediate: true });
  const classes = computed(() => [...new Map(data.value?.items.flatMap((t) => t.classes).map((c) => [c.classId, c]) ?? []).values()]);
  async function load() {
    if (!session.user || session.checking || session.error) return;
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
    const query = toQuery(taskFilters({ ...form, page: "1", pageSize: String(filters.value.pageSize), gradeLevel: form.gradeLevel ? String(form.gradeLevel) : "" }));
    const previous = route.fullPath; await router.replace({ query }); if (previous === route.fullPath) await load();
  }
  function page(page: number, pageSize = filters.value.pageSize) { return router.replace({ query: toQuery({ ...filters.value, page, pageSize }) }); }
  watch(() => JSON.stringify([filters.value, session.user?.id, session.scopeEpoch]), load, { immediate: true });
  onUnmounted(() => { sequence++; controller?.abort(); });
  return { filters, form, data, classes, availability: clock.availability, loading, error, load, search, page };
}
