import { onScopeDispose, reactive, ref, shallowRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { liveErrorMessage, StaleSessionError } from "../../http";
import { useLiveSession } from "../../session";
import { DEFAULT_SUBJECT, subjects } from "../../subjects";
import { useSubjectCatalog } from "../../subject-catalog";
import { sameInstant } from "../../tasks/timing";
import type { GradeAnalysis, KnowledgeView } from "../cohort/types";
import { loadTaughtScope, preferredTaughtGrade } from "../../taught-scope";
import { useGradeAnalysisApi } from "./api";
import { dateRange, gradeAnalysisLocation, gradeQuery, gradeRequest, rangeDays, scopeError } from "./location";
import { assertGradeAnalysis } from "./model";

export function useGradeAnalysis() {
  const session = useLiveSession();
  const route = useRoute();
  const router = useRouter();
  const api = useGradeAnalysisApi();
  const catalog = useSubjectCatalog();
  const owner = session.principalKey;
  const actorId = session.user?.id;
  const workspace = session.workspaceEpoch;
  const anchor = session.state?.serverTime ?? new Date().toISOString();
  const location = () => gradeAnalysisLocation(route.query, anchor);
  const data = shallowRef<GradeAnalysis | null>(null);
  const loading = ref(false);
  const error = ref("");
  const form = reactive({ schoolYear: "", gradeLevel: 0, subject: "", fromDay: "", toDay: "", commonPapersOnly: false });
  let alive = true;
  let sequence = 0;
  let formKey = "";
  let controller: AbortController | undefined;
  const sameOwner = () => alive && !!owner && session.principalKey === owner && session.workspaceEpoch === workspace && session.user?.id === actorId && session.user?.role === "teacher" && !session.checking && !session.error;

  watch(() => JSON.stringify([location().schoolYear, location().gradeLevel, location().subject, location().from, location().to, location().commonPapersOnly]), key => {
    if (key === formKey) return;
    formKey = key;
    const current = location();
    Object.assign(form, { schoolYear: current.schoolYear, gradeLevel: current.gradeLevel, subject: current.subject, commonPapersOnly: current.commonPapersOnly, ...rangeDays(current.from, current.to) });
  }, { immediate: true });

  function clear() {
    sequence++;
    controller?.abort();
    data.value = null;
    loading.value = false;
    error.value = "";
  }

  async function load() {
    if (!sameOwner()) return;
    controller?.abort();
    const ticket = ++sequence;
    const current = location();
    if (!current.subject) {
      loading.value = true;
      error.value = "";
      try {
        await catalog.load();
        if (ticket !== sequence || !sameOwner()) return;
        const subject = subjects.value.includes(DEFAULT_SUBJECT) ? DEFAULT_SUBJECT : subjects.value[0] ?? "";
        if (!subject) { error.value = "请选择分析学科。"; loading.value = false; return; }
        await router.replace({ query: gradeQuery({ ...current, subject }) });
      } catch (failure) {
        if (ticket === sequence && sameOwner()) error.value = liveErrorMessage(failure);
      } finally { if (ticket === sequence) loading.value = false; }
      return;
    }
    const explicitGrade = route.query.grade !== undefined;
    const probe = current.gradeLevel || 1;
    if (explicitGrade && !current.gradeLevel) { data.value = null; error.value = "请选择 1 到 12 年级。"; loading.value = false; return; }
    const invalid = current.gradeLevel ? scopeError(current) : "";
    if (invalid) { data.value = null; error.value = invalid; loading.value = false; return; }
    const canonical = gradeQuery(current);
    if (["schoolYear", "subject", "from", "to", "knowledgeView", "common"].some(key => (route.query[key] ?? undefined) !== canonical[key as keyof typeof canonical])) {
      await router.replace({ query: canonical });
      return;
    }
    const filters = gradeRequest({ ...current, gradeLevel: probe });
    const abort = new AbortController();
    controller = abort;
    const epoch = session.scopeEpoch;
    loading.value = true;
    error.value = "";
    try {
      const result = await api.analysis(probe, filters, abort.signal);
      if (ticket !== sequence || epoch !== session.scopeEpoch || !sameOwner()) return;
      if (!explicitGrade) {
        const grades = result.options.gradesByYear[current.schoolYear] ?? [];
        let taught: number[] = [];
        try { taught = (await loadTaughtScope()).grades; } catch { taught = []; }
        if (ticket !== sequence || !sameOwner()) return;
        const preferred = preferredTaughtGrade(taught, grades) ?? probe;
        await router.replace({ query: gradeQuery({ ...current, gradeLevel: preferred }) });
        return;
      }
      assertGradeAnalysis(result, { ...filters, gradeLevel: probe });
      const previous = data.value?.scope;
      if (previous && (previous.schoolYear !== filters.schoolYear || previous.gradeLevel !== probe || previous.subject !== filters.subject || !sameInstant(previous.from, filters.from) || !sameInstant(previous.to, filters.to) || previous.commonPapersOnly !== filters.commonPapersOnly)) data.value = null;
      data.value = result;
    } catch (failure) {
      if (ticket === sequence && epoch === session.scopeEpoch && sameOwner() && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure);
    } finally { if (ticket === sequence) loading.value = false; }
  }

  function search() {
    try {
      const range = dateRange(form.fromDay, form.toDay);
      const grades = data.value?.options.gradesByYear[form.schoolYear] ?? [];
      const gradeLevel = grades.includes(form.gradeLevel) ? form.gradeLevel : grades[0] ?? form.gradeLevel;
      return router.push({ query: gradeQuery({ ...location(), schoolYear: form.schoolYear.trim(), gradeLevel, subject: form.subject.trim(), from: range.from, to: range.to, commonPapersOnly: form.commonPapersOnly }) });
    } catch (failure) {
      error.value = failure instanceof Error ? failure.message : "请选择有效的日期。";
      return Promise.resolve();
    }
  }

  function setView(knowledgeView: KnowledgeView) {
    return router.replace({ query: gradeQuery({ ...location(), knowledgeView }) });
  }

  onScopeDispose(() => { alive = false; controller?.abort(); });
  watch(() => [location().schoolYear, location().gradeLevel, location().subject, location().from, location().to, location().commonPapersOnly, location().knowledgeView, session.scopeEpoch, owner] as const, () => { if (sameOwner()) void load(); else clear(); }, { immediate: true });

  return { location, data, loading, error, form, search, setView, load };
}
