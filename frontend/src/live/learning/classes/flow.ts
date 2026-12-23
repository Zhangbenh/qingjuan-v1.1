import { computed, onScopeDispose, reactive, ref, shallowRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { liveErrorMessage, StaleSessionError } from "../../http";
import { useRosterApi } from "../../roster/api";
import { loadTaughtScope, preferredTaughtClass } from "../../taught-scope";
import { useLiveSession } from "../../session";
import { DEFAULT_SUBJECT, subjects } from "../../subjects";
import { useSubjectCatalog } from "../../subject-catalog";
import type { ClassSummary } from "../../types";
import { sameInstant } from "../../tasks/timing";
import type { ClassAnalysis, KnowledgeView } from "../cohort/types";
import { useClassAnalysisApi } from "./api";
import { classAnalysisLocation, classQuery, classRequest, dateRange, rangeDays, scopeError } from "./location";
import { assertClassAnalysis } from "./model";

export function useClassAnalysis() {
  const session = useLiveSession();
  const route = useRoute();
  const router = useRouter();
  const api = useClassAnalysisApi();
  const roster = useRosterApi();
  const catalog = useSubjectCatalog();
  const owner = session.principalKey;
  const actorId = session.user?.id;
  const workspace = session.workspaceEpoch;
  const anchor = session.state?.serverTime ?? new Date().toISOString();
  const location = computed(() => classAnalysisLocation(route.params.classId, route.query, anchor));
  const data = shallowRef<ClassAnalysis | null>(null);
  const classes = shallowRef<ClassSummary[]>([]);
  const loading = ref(false);
  const error = ref("");
  const form = reactive({ subject: "", fromDay: "", toDay: "", includeArchived: false });
  let alive = true;
  let sequence = 0;
  let loadedKey = "";
  let formKey = "";
  let controller: AbortController | undefined;
  const sameOwner = () => alive && !!owner && session.principalKey === owner && session.workspaceEpoch === workspace && session.user?.id === actorId && session.user?.role === "teacher" && !session.checking && !session.error;

  watch(() => JSON.stringify([location.value.classId, location.value.subject, location.value.from, location.value.to, location.value.includeArchived]), key => {
    if (key === formKey) return;
    formKey = key;
    Object.assign(form, { subject: location.value.subject, includeArchived: location.value.includeArchived, ...rangeDays(location.value.from, location.value.to) });
  }, { immediate: true });

  function clear() {
    sequence++;
    controller?.abort();
    data.value = null;
    loading.value = false;
    error.value = "";
    loadedKey = "";
  }

  async function loadClasses() {
    const status = location.value.includeArchived && session.user?.isAdmin ? "all" : "active";
    const first = await roster.listClasses({ page: 1, pageSize: 100, keyword: "", status, scope: "visible" });
    const items = [...first.items];
    const pages = Math.min(Math.ceil(first.total / first.pageSize), 10);
    for (let page = 2; page <= pages; page += 1) {
      const next = await roster.listClasses({ page, pageSize: 100, keyword: "", status, scope: "visible" });
      items.push(...next.items);
    }
    classes.value = items;
  }

  async function load() {
    if (!sameOwner()) return;
    controller?.abort();
    const ticket = ++sequence;
    const current = location.value;
    const invalid = scopeError(current);
    if (!current.classId) {
      loading.value = true;
      error.value = "";
      try {
        await loadClasses();
        if (ticket !== sequence || !sameOwner()) return;
        let teaching: typeof classes.value = [];
        try { teaching = (await loadTaughtScope()).classes; } catch { teaching = []; }
        if (ticket !== sequence || !sameOwner()) return;
        const first = preferredTaughtClass(teaching, classes.value);
        if (!first) { error.value = "当前没有可查看的班级。"; loading.value = false; return; }
        await router.replace({ path: `/live/teacher/learning/classes/${first.id}`, query: classQuery({ ...current, classId: first.id }) });
      } catch (failure) {
        if (ticket === sequence && sameOwner()) error.value = liveErrorMessage(failure);
      } finally { if (ticket === sequence) loading.value = false; }
      return;
    }
    if (!current.subject) {
      await catalog.load();
      if (ticket !== sequence || !sameOwner()) return;
      const subject = subjects.value.includes(DEFAULT_SUBJECT) ? DEFAULT_SUBJECT : subjects.value[0] ?? "";
      if (!subject) { error.value = "请选择分析学科。"; return; }
      await router.replace({ query: classQuery({ ...current, subject }) });
      return;
    }
    if (invalid) { data.value = null; loadedKey = ""; error.value = invalid; loading.value = false; return; }
    const canonical = classQuery(current);
    if (["subject", "from", "to", "knowledgeView", "archived", "pointId", "returnTo"].some(key => (route.query[key] ?? undefined) !== canonical[key as keyof typeof canonical])) {
      await router.replace({ query: canonical });
      return;
    }
    const filters = classRequest(current);
    const key = JSON.stringify([current.classId, filters]);
    const previous = data.value?.scope;
    if (previous && (previous.classId !== current.classId || previous.subject !== filters.subject || !sameInstant(previous.from, filters.from) || !sameInstant(previous.to, filters.to))) data.value = null;
    const abort = new AbortController();
    controller = abort;
    const epoch = session.scopeEpoch;
    loading.value = true;
    error.value = "";
    try {
      if (!classes.value.length) await loadClasses();
      const result = await api.analysis(current.classId, filters, abort.signal);
      assertClassAnalysis(result, current.classId, filters);
      if (ticket !== sequence || epoch !== session.scopeEpoch || !sameOwner()) return;
      data.value = result;
      loadedKey = key;
    } catch (failure) {
      if (ticket === sequence && epoch === session.scopeEpoch && sameOwner() && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure);
    } finally { if (ticket === sequence) loading.value = false; }
  }

  function search() {
    try {
      const range = dateRange(form.fromDay, form.toDay);
      return router.push({ query: classQuery({ ...location.value, subject: form.subject.trim(), from: range.from, to: range.to, includeArchived: form.includeArchived, pointId: undefined }) });
    } catch (failure) {
      error.value = failure instanceof Error ? failure.message : "请选择有效的日期。";
      return Promise.resolve();
    }
  }

  function chooseClass(classId: string) {
    return router.push({ path: `/live/teacher/learning/classes/${classId}`, query: classQuery({ ...location.value, pointId: undefined }) });
  }

  function selectPoint(pointId: string) {
    const next = location.value.pointId === pointId ? undefined : pointId;
    return router.replace({ query: classQuery({ ...location.value, pointId: next }) });
  }

  function setView(knowledgeView: KnowledgeView) {
    return router.replace({ query: classQuery({ ...location.value, knowledgeView }) });
  }
  const isAdmin = computed(() => session.user?.isAdmin === true);

  onScopeDispose(() => { alive = false; controller?.abort(); });
  watch(() => [location.value.classId, location.value.subject, location.value.from, location.value.to, location.value.pointId, location.value.includeArchived, session.scopeEpoch, owner] as const, () => { if (sameOwner()) void load(); else clear(); }, { immediate: true });

  return { location, data, classes, loading, error, form, loadedKey, isAdmin, search, chooseClass, selectPoint, setView, load };
}
