import { computed, onUnmounted, reactive, ref, shallowRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useLiveSession } from "../session";
import { StaleSessionError, liveErrorMessage } from "../http";
import { defaultGradeChoice, explicitGradeChoice, gradeChoiceQuery, gradeChoiceValue, loadTaughtScope, type GradeChoice } from "../taught-scope";
import { usePaperApi } from "./api";
import { assertPaperDetail, draftFromPaper, paperFilters, paperQuery } from "./model";
import type { PaperDetail, PaperDraft, PaperPage } from "./types";
export function usePaperList() {
  const api = usePaperApi(), session = useLiveSession(), route = useRoute(), router = useRouter();
  const filters = computed(() => paperFilters(route.query));
  const form = reactive({ keyword: "", subject: "", status: "all", owner: "all" as "all" | "mine", gradeChoice: "" as GradeChoice });
  const taughtGrades = ref<number[]>([]);
  let defaultsKey = "";
  watch(filters, (f) => Object.assign(form, { keyword: f.keyword, subject: f.subject ?? "", status: f.status, owner: f.owner ?? "all", gradeChoice: gradeChoiceValue(f) }), { immediate: true });
  const data = shallowRef<PaperPage | null>(null), preview = shallowRef<PaperDetail | null>(null);
  const previewDraft = computed(() => preview.value ? draftFromPaper(preview.value) : null);
  const loading = ref(false), previewLoading = ref(false), error = ref(""), previewError = ref("");
  const createOpen = ref(false), createBusy = ref(false), createError = ref("");
  let sequence = 0, previewSequence = 0, controller: AbortController | undefined, previewController: AbortController | undefined;
  async function ensureTaught() {
    try { taughtGrades.value = (await loadTaughtScope()).grades; }
    catch { taughtGrades.value = []; }
  }
  async function applyDefaults() {
    if (!session.user || session.checking || session.error) return false;
    if (explicitGradeChoice(route.query)) { void ensureTaught(); return false; }
    await ensureTaught();
    if (explicitGradeChoice(route.query)) return false;
    const query = { ...paperQuery(filters.value), ...Object.fromEntries(Object.entries(defaultGradeChoice(taughtGrades.value)).map(([name, value]) => [name, String(value)])), ...(typeof route.query.previewId === "string" ? { previewId: route.query.previewId } : {}), ...(typeof route.query.previewPage === "string" ? { previewPage: route.query.previewPage } : {}) };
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
    loading.value = true; error.value = ""; data.value = null;
    try {
      const result = await api.list(filters.value, abort.signal);
      if (ticket !== sequence) return;
      data.value = result;
      if (!result.items.length && result.total > 0 && filters.value.page > Math.ceil(result.total / filters.value.pageSize)) void router.replace({ query: { ...route.query, page: String(Math.ceil(result.total / filters.value.pageSize)) } });
    } catch (failure) { if (ticket === sequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure); }
    finally { if (ticket === sequence) loading.value = false; }
  }
  async function loadPreview() {
    previewController?.abort(); const ticket = ++previewSequence; preview.value = null; previewError.value = ""; previewLoading.value = false;
    const id = typeof route.query.previewId === "string" ? route.query.previewId : "";
    if (!id || !session.user || session.checking || session.error) return;
    const abort = new AbortController(); previewController = abort; previewLoading.value = true;
    try { const result = await api.get(id, abort.signal); assertPaperDetail(result); if (ticket === previewSequence) preview.value = result; }
    catch (failure) { if (ticket === previewSequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) previewError.value = liveErrorMessage(failure); }
    finally { if (ticket === previewSequence) previewLoading.value = false; }
  }
  watch(() => JSON.stringify([filters.value, session.user?.id, session.scopeEpoch, route.query.gradeScope, route.query.gradeLevel]), load, { immediate: true });
  watch(() => JSON.stringify([route.query.previewId, session.user?.id, session.scopeEpoch]), loadPreview, { immediate: true });
  onUnmounted(() => { sequence++; previewSequence++; controller?.abort(); previewController?.abort(); });
  async function search() {
    const previous = route.fullPath;
    await router.replace({ query: paperQuery(paperFilters({ keyword: form.keyword, subject: form.subject, status: form.status, owner: form.owner, page: "1", pageSize: String(filters.value.pageSize), ...gradeChoiceQuery(form.gradeChoice || ""), gradeLevel: typeof form.gradeChoice === "number" ? String(form.gradeChoice) : "" })) });
    if (previous === route.fullPath) await load();
  }
  function page(page: number, pageSize = filters.value.pageSize) { return router.replace({ query: { ...paperQuery({ ...filters.value, page, pageSize }), ...(route.query.previewId ? { previewId: route.query.previewId } : {}) } }); }
  function openPreview(id: string) { return router.replace({ query: { ...route.query, previewId: id } }); }
  function closePreview() { previewSequence++; previewController?.abort(); preview.value = null; return router.replace({ query: { ...route.query, previewId: undefined } }); }
  function edit(id: string) { return router.push({ path: `/live/teacher/papers/${id}/edit`, query: paperQuery(filters.value) }); }
  async function openCreate() {
    createError.value = "";
    await ensureTaught();
    createOpen.value = true;
  }
  async function startNewPaper(info: Pick<PaperDraft, "title" | "subject" | "description" | "gradeLevel">, createMode: "manual" | "auto" = "manual") {
    if (!createOpen.value || createBusy.value) return;
    createBusy.value = true;
    createError.value = "";
    try {
      const failure = await router.push({
        path: "/live/teacher/papers/new",
        query: paperQuery(filters.value),
        state: { qingjuanNewPaper: { ...info }, qingjuanNewPaperOwner: session.principalKey, qingjuanNewPaperAuto: createMode === "auto" },
      });
      if (failure) createError.value = "未能进入组卷页，请重试。";
      else createOpen.value = false;
    } catch {
      createError.value = "未能进入组卷页，请重试。";
    } finally {
      createBusy.value = false;
    }
  }
  return { route, filters, form, data, preview, previewDraft, taughtGrades, loading, previewLoading, error, previewError, load, loadPreview, search, page, openPreview, closePreview, edit, createOpen, createBusy, createError, openCreate, startNewPaper };
}
