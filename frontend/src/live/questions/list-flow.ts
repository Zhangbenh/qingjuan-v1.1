import { computed, onUnmounted, reactive, ref, shallowRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessageBox } from "element-plus";
import { useLiveSession } from "../session";
import { StaleSessionError, liveErrorMessage } from "../http";
import { useQuestionApi } from "./api";
import { filterQuery, filtersFromQuery } from "./model";
import type { QuestionDetail, QuestionPage, QuestionSummary } from "./types";
export function useQuestionList(enabled: () => boolean = () => true, reloadBrowse?: () => Promise<void>) {
  const api = useQuestionApi(), session = useLiveSession(), route = useRoute(), router = useRouter();
  const filters = computed(() => filtersFromQuery(route.query));
  const form = reactive({ keyword: "", questionType: "", subject: "", status: "active", knowledgeNodeIds: [] as string[], knowledgeMatch: "any" as "any" | "all" });
  watch(filters, (f) => Object.assign(form, { keyword: f.keyword, questionType: f.questionType ?? "", subject: f.subject ?? "", status: f.status, knowledgeNodeIds: f.knowledgeNodeIds ?? [], knowledgeMatch: f.knowledgeMatch ?? "any" }), { immediate: true });
  const data = shallowRef<QuestionPage | null>(null), preview = shallowRef<QuestionDetail | null>(null);
  // An unloaded list is not an empty list: retain the last confirmed total while paging.
  const paginationTotal = ref<number | null>(null);
  const loading = ref(false), previewLoading = ref(false), saving = ref(false), error = ref(""), previewError = ref(""), notice = ref(typeof route.query.knowledgeTag === "string" ? "旧知识点名称筛选已停用，请从标准目录重新选择。" : "");
  let sequence = 0, previewSequence = 0, controller: AbortController | undefined, previewController: AbortController | undefined;
  watch(() => JSON.stringify([session.user?.id, session.scopeEpoch]), () => {
    sequence++; controller?.abort(); data.value = null; paginationTotal.value = null; loading.value = false;
  }, { flush: "sync" });
  async function load() {
    if (!enabled() || !session.user || session.checking || session.error) return;
    controller?.abort(); const abort = new AbortController(); controller = abort; const ticket = ++sequence;
    loading.value = true; error.value = ""; data.value = null;
    try {
      const result = await api.list(filters.value, abort.signal);
      if (ticket !== sequence) return;
      data.value = result; paginationTotal.value = result.total;
      const lastPage = Math.max(1, Math.ceil(result.total / filters.value.pageSize));
      if (filters.value.page > lastPage) void router.replace({ query: { ...route.query, page: String(lastPage) } });
    } catch (failure) { if (ticket === sequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure); }
    finally { if (ticket === sequence) loading.value = false; }
  }
  async function loadPreview() {
    previewController?.abort(); const ticket = ++previewSequence; preview.value = null; previewError.value = ""; previewLoading.value = false;
    const id = typeof route.query.previewId === "string" ? route.query.previewId : "";
    if (!id || !session.user || session.checking || session.error) return;
    const abort = new AbortController(); previewController = abort; previewLoading.value = true;
    try { const result = await api.get(id, abort.signal); if (ticket === previewSequence) preview.value = result; }
    catch (failure) { if (ticket === previewSequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) previewError.value = liveErrorMessage(failure); }
    finally { if (ticket === previewSequence) previewLoading.value = false; }
  }
  watch(() => JSON.stringify([enabled(), filters.value, session.user?.id, session.scopeEpoch]), () => {
    if (enabled()) void load();
    else { sequence++; controller?.abort(); loading.value = false; error.value = ""; }
  }, { immediate: true });
  watch(() => JSON.stringify([route.query.previewId, session.user?.id, session.scopeEpoch]), loadPreview, { immediate: true });
  onUnmounted(() => { sequence++; previewSequence++; controller?.abort(); previewController?.abort(); });
  async function search() {
    const next = filtersFromQuery({ ...form, page: "1", pageSize: String(filters.value.pageSize) });
    const previous = route.fullPath;
    await router.replace({ query: filterQuery(next) });
    if (previous === route.fullPath) await load();
  }
  function page(page: number, pageSize = filters.value.pageSize) { return router.replace({ query: { ...filterQuery({ ...filters.value, page, pageSize }), ...(route.query.previewId ? { previewId: route.query.previewId } : {}) } }); }
  function openPreview(id: string) { return router.replace({ query: { ...route.query, previewId: id } }); }
  function closePreview() { previewSequence++; previewController?.abort(); preview.value = null; return router.replace({ query: { ...route.query, previewId: undefined } }); }
  function edit(id?: string) { return router.push({ path: id ? `/live/teacher/questions/${id}/edit` : "/live/teacher/questions/new", query: enabled() ? filterQuery(filters.value) : { bank: "browse" } }); }
  async function setStatus(row: QuestionSummary | QuestionDetail) {
    if (row.status === "draft") return;
    const next = row.status === "active" ? "archived" : "active";
    try { await ElMessageBox.confirm(next === "archived" ? "归档后只读，已有试卷副本和图片引用保留。" : "恢复后可继续编辑这道题。", next === "archived" ? "归档题目" : "恢复题目", { confirmButtonText: "确认", cancelButtonText: "取消", type: "warning" }); }
    catch { return; }
    saving.value = true; error.value = "";
    try {
      const result = await api.status(row.id, next, row.updatedAt);
      if (preview.value?.id === result.id) preview.value = result;
      notice.value = next === "archived" ? "题目已归档。" : "题目已恢复。";
      if (enabled()) await load();
      else await reloadBrowse?.();
      if (error.value) notice.value = "状态已保存，但列表读取失败。请只重试读取。";
    } catch (failure) { if (!(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure); }
    finally { saving.value = false; }
  }
  return { route, filters, form, data, paginationTotal, preview, loading, previewLoading, saving, error, previewError, notice, load, loadPreview, search, page, openPreview, closePreview, edit, setStatus };
}
