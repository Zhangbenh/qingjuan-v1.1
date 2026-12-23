import { computed, onUnmounted, reactive, ref, shallowRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useLiveSession } from "../session";
import { StaleSessionError, liveErrorMessage } from "../http";
import { useTaskContext } from "./detail-flow";
import { useTaskApi } from "./api";
import { keepReturnTo } from "../navigation/return-to";
import { assertCollection, collectionFilters, toQuery } from "./model";
import type { CollectionPage } from "./types";
export function useCollection() {
  const { task } = useTaskContext(), route = useRoute(), router = useRouter(), session = useLiveSession(), api = useTaskApi();
  const filters = computed(() => collectionFilters(route.query)), form = reactive({ classId: "", answerStatus: "", gradingStatus: "", keyword: "" });
  const data = shallowRef<CollectionPage | null>(null), loading = ref(false), error = ref("");
  let sequence = 0, controller: AbortController | undefined;
  watch(filters, (f) => Object.assign(form, { classId: f.classId ?? "", answerStatus: f.answerStatus ?? "", gradingStatus: f.gradingStatus ?? "", keyword: f.keyword }), { immediate: true });
  async function load() {
    const current = task.value; if (!current || !session.user || session.checking || session.error) return;
    controller?.abort(); const abort = new AbortController(); controller = abort; const ticket = ++sequence, requested = { ...filters.value };
    loading.value = true; error.value = ""; data.value = null;
    try { const result = await api.collection(current.taskId, requested, abort.signal); assertCollection(result, current, requested); if (ticket !== sequence || task.value?.taskId !== current.taskId) return; data.value = result; if (!result.items.length && result.total > 0 && requested.page > Math.ceil(result.total / requested.pageSize)) void router.replace({ query: keepReturnTo(toQuery({ ...requested, page: Math.ceil(result.total / requested.pageSize) }), route.query) }); }
    catch (failure) { if (ticket === sequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure); }
    finally { if (ticket === sequence) loading.value = false; }
  }
  async function search() { const previous = route.fullPath; await router.replace({ query: keepReturnTo(toQuery(collectionFilters({ ...form, page: "1", pageSize: String(filters.value.pageSize) })), route.query) }); if (previous === route.fullPath) await load(); }
  function page(page: number, pageSize = filters.value.pageSize) { return router.replace({ query: keepReturnTo(toQuery({ ...filters.value, page, pageSize }), route.query) }); }
  watch(() => JSON.stringify([filters.value, task.value?.taskId, task.value?.status, session.user?.id, session.scopeEpoch]), load, { immediate: true });
  onUnmounted(() => { sequence++; controller?.abort(); });
  return { task, filters, form, data, loading, error, load, search, page };
}
