import { computed, onScopeDispose, reactive, ref, shallowRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { liveErrorMessage, StaleSessionError } from "../../http";
import { useLiveSession } from "../../session";
import { learningGeneration } from "../memory";
import { defaultGradeChoice, explicitGradeChoice, gradeChoiceQuery, gradeChoiceValue, loadTaughtScope, type GradeChoice } from "../../taught-scope";
import { useStudentLearningApi } from "./api";
import { defaultRange, listQuery, studentFilters, studentListPath } from "./location";
import { withReturnTo } from "../../navigation/return-to";
import { rememberStudentQuery } from "./selection-memory";
import { assertStudentClassPage } from "./model";
import type { LearningClassOption, LearningStudent, LearningStudentClassPage } from "./types";

export function useStudentList() {
  const session = useLiveSession(), route = useRoute(), router = useRouter(), api = useStudentLearningApi();
  const owner = session.principalKey, workspace = session.workspaceEpoch, generation = learningGeneration();
  const filters = computed(() => studentFilters(route.query)), form = reactive({ keyword: "", classId: "", gradeChoice: "" as GradeChoice });
  const data = shallowRef<LearningStudentClassPage | null>(null), loading = ref(false), error = ref("");
  const classes = shallowRef<LearningClassOption[]>([]), subjects = shallowRef<string[]>([]);
  const taughtGrades = ref<number[]>([]);
  const subject = computed(() => filters.value.subject ?? data.value?.subject ?? "");
  let alive = true, sequence = 0, loadedKey = "", defaultsKey = "", controller: AbortController | undefined;
  const sameOwner = () => alive && !!owner && session.principalKey === owner && session.workspaceEpoch === workspace && learningGeneration() === generation && session.user?.role === "teacher" && !session.checking && !session.error;
  watch(() => JSON.stringify([filters.value.keyword, filters.value.classId, filters.value.gradeLevel, filters.value.gradeScope]), () => Object.assign(form, { keyword: filters.value.keyword, classId: filters.value.classId ?? "", gradeChoice: gradeChoiceValue(filters.value) }), { immediate: true });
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
    const query = { ...listQuery(filters.value), ...Object.fromEntries(Object.entries(defaultGradeChoice(taughtGrades.value)).map(([name, value]) => [name, String(value)])) };
    const key = JSON.stringify([owner, query]);
    if (defaultsKey === key) return false;
    defaultsKey = key;
    await router.replace({ query });
    return true;
  }
  async function load() {
    if (!sameOwner()) return;
    if (await applyDefaults()) return;
    const applied = { ...filters.value }, key = JSON.stringify(applied), epoch = session.scopeEpoch, ticket = ++sequence;
    if (key !== loadedKey) data.value = null;
    controller?.abort(); const abort = new AbortController(); controller = abort; loading.value = true; error.value = "";
    try {
      const result = await api.list(applied, abort.signal); assertStudentClassPage(result, applied);
      if (ticket !== sequence || epoch !== session.scopeEpoch || !sameOwner()) return;
      if (result.total && applied.page > Math.ceil(result.total / applied.pageSize)) { await router.replace({ query: listQuery({ ...applied, page: Math.ceil(result.total / applied.pageSize) }) }); return; }
      data.value = result;
      classes.value = result.classes;
      subjects.value = result.subjects;
      loadedKey = key;
      rememberStudentQuery(owner, applied, generation);
    } catch (failure) { if (ticket === sequence && sameOwner() && epoch === session.scopeEpoch && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure); }
    finally { if (ticket === sequence) loading.value = false; }
  }
  async function search() {
    const next = studentFilters({ keyword: form.keyword, classId: form.classId, subject: filters.value.subject ?? "", page: "1", pageSize: String(filters.value.pageSize), ...gradeChoiceQuery(form.gradeChoice || ""), gradeLevel: typeof form.gradeChoice === "number" ? String(form.gradeChoice) : "" });
    const previous = JSON.stringify(filters.value); await router.replace({ query: listQuery(next) }); if (previous === JSON.stringify(next)) await load();
  }
  function changeSubject(value: string) {
    return router.replace({ query: listQuery({ ...filters.value, subject: value, page: 1 }) });
  }
  function changeGrade(value: GradeChoice) {
    form.gradeChoice = value;
    return router.replace({ query: listQuery(studentFilters({ keyword: filters.value.keyword, classId: filters.value.classId ?? "", subject: filters.value.subject ?? "", ...gradeChoiceQuery(value), gradeLevel: typeof value === "number" ? String(value) : "", page: "1", pageSize: String(filters.value.pageSize) })) });
  }
  function page(page: number, pageSize = filters.value.pageSize) { return router.replace({ query: listQuery({ ...filters.value, page, pageSize }) }); }
  function target(student: LearningStudent) {
    const selectedSubject = subject.value || student.lastSubject || "";
    const range = defaultRange(data.value?.asOf ?? session.state?.serverTime ?? new Date().toISOString());
    return withReturnTo({ path: `${studentListPath}/${student.studentId}`, query: { ...(selectedSubject ? { subject: selectedSubject } : {}), ...range, page: "1", pageSize: "20", knowledgeView: "unit", knowledgePage: "1" } }, route);
  }
  function clear() { sequence++; controller?.abort(); data.value = null; error.value = ""; classes.value = []; subjects.value = []; loading.value = false; loadedKey = ""; }
  watch(() => JSON.stringify([session.principalKey, session.workspaceEpoch]), () => { if (session.principalKey !== owner || session.workspaceEpoch !== workspace) clear(); });
  watch(() => JSON.stringify([filters.value, session.principalKey, session.scopeEpoch, session.checking, session.error, route.query.gradeScope, route.query.gradeLevel]), load, { immediate: true });
  onScopeDispose(() => { alive = false; clear(); });
  return { filters, form, data, classes, subjects, subject, taughtGrades, loading, error, load, search, changeSubject, changeGrade, page, target };
}
