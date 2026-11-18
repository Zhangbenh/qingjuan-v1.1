import { computed, onScopeDispose, reactive, ref, shallowRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { liveErrorMessage, StaleSessionError } from "../../http";
import { useLiveSession } from "../../session";
import { learningGeneration } from "../memory";
import { useStudentLearningApi } from "./api";
import { defaultRange, listQuery, studentFilters, studentListPath } from "./location";
import { rememberStudentQuery } from "./selection-memory";
import { assertStudentPage } from "./model";
import type { LearningStudent, LearningStudentPage } from "./types";

export function useStudentList() {
  const session = useLiveSession(), route = useRoute(), router = useRouter(), api = useStudentLearningApi();
  const owner = session.principalKey, workspace = session.workspaceEpoch, generation = learningGeneration();
  const filters = computed(() => studentFilters(route.query)), form = reactive({ keyword: "", classId: "" });
  const data = shallowRef<LearningStudentPage | null>(null), loading = ref(false), error = ref("");
  let alive = true, sequence = 0, loadedKey = "", controller: AbortController | undefined;
  const sameOwner = () => alive && !!owner && session.principalKey === owner && session.workspaceEpoch === workspace && learningGeneration() === generation && session.user?.role === "teacher" && !session.checking && !session.error;
  watch(() => JSON.stringify([filters.value.keyword, filters.value.classId]), () => Object.assign(form, { keyword: filters.value.keyword, classId: filters.value.classId ?? "" }), { immediate: true });
  async function load() {
    if (!sameOwner()) return;
    const applied = { ...filters.value }, key = JSON.stringify(applied), epoch = session.scopeEpoch, ticket = ++sequence;
    if (key !== loadedKey) data.value = null;
    controller?.abort(); const abort = new AbortController(); controller = abort; loading.value = true; error.value = "";
    try {
      const result = await api.list(applied, abort.signal); assertStudentPage(result, applied);
      if (ticket !== sequence || epoch !== session.scopeEpoch || !sameOwner()) return;
      if (result.total && applied.page > Math.ceil(result.total / applied.pageSize)) { await router.replace({ query: listQuery({ ...applied, page: Math.ceil(result.total / applied.pageSize) }) }); return; }
      data.value = result; loadedKey = key; rememberStudentQuery(owner, applied, generation);
    } catch (failure) { if (ticket === sequence && sameOwner() && epoch === session.scopeEpoch && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure); }
    finally { if (ticket === sequence) loading.value = false; }
  }
  async function search() {
    const next = studentFilters({ keyword: form.keyword, classId: form.classId, page: "1", pageSize: String(filters.value.pageSize) });
    const previous = JSON.stringify(filters.value); await router.replace({ query: listQuery(next) }); if (previous === JSON.stringify(next)) await load();
  }
  function page(page: number, pageSize = filters.value.pageSize) { return router.replace({ query: listQuery({ ...filters.value, page, pageSize }) }); }
  function target(student: LearningStudent) {
    const subject = student.lastSubject ?? (data.value?.subjects.length === 1 ? data.value.subjects[0]! : "");
    const range = defaultRange(data.value?.asOf ?? session.state?.serverTime ?? new Date().toISOString());
    return { path: `${studentListPath}/${student.studentId}`, query: { ...(subject ? { subject } : {}), ...range, page: "1", pageSize: "20", knowledgePage: "1" } };
  }
  function clear() { sequence++; controller?.abort(); data.value = null; error.value = ""; loading.value = false; loadedKey = ""; }
  watch(() => JSON.stringify([session.principalKey, session.workspaceEpoch]), () => { if (session.principalKey !== owner || session.workspaceEpoch !== workspace) clear(); });
  watch(() => JSON.stringify([filters.value, session.principalKey, session.scopeEpoch, session.checking, session.error]), load, { immediate: true });
  onScopeDispose(() => { alive = false; clear(); });
  return { filters, form, data, loading, error, load, search, page, target };
}
