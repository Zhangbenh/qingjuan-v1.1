import { computed, onUnmounted, ref, shallowRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { LiveApiError, StaleSessionError, liveErrorMessage } from "../http";
import { useLiveSession } from "../session";
import { useQuestionImportJobsApi } from "./api";
import { importJobShouldPoll, importJobWaitingForProvider, type ImportJob, type ImportJobPage } from "./types";

const positive = (v: unknown, fallback: number, max = 100000) => typeof v === "string" && /^[1-9][0-9]*$/.test(v) && Number(v) <= max ? Number(v) : fallback;
const cooldownPollInterval = 12_000;
export function useImportJobList() {
  const api = useQuestionImportJobsApi(), session = useLiveSession(), route = useRoute(), router = useRouter();
  const filters = computed(() => ({ page: positive(route.query.page, 1), pageSize: positive(route.query.pageSize, 20, 100), ...(typeof route.query.bookId === "string" && route.query.bookId ? { bookId: route.query.bookId } : {}), ...(typeof route.query.status === "string" && ["queued", "running", "completed", "partially_failed", "failed"].includes(route.query.status) ? { status: route.query.status } : {}) }));
  const data = shallowRef<ImportJobPage | null>(null), loading = ref(false), error = ref("");
  const paused = computed(() => session.checking || !!session.error || !session.user);
  let sequence = 0, controller: AbortController | undefined, timer: ReturnType<typeof setTimeout> | undefined;
  function stop() { sequence++; controller?.abort(); if (timer) clearTimeout(timer); loading.value = false; }
  async function read(background = false) {
    stop(); if (paused.value) return;
    const ticket = sequence, abort = new AbortController(); controller = abort;
    if (!background) loading.value = true;
    try {
      const result = await api.list(filters.value, abort.signal);
      if (ticket !== sequence) return;
      data.value = result;
      error.value = "";
      const pending = result.items.filter(importJobShouldPoll);
      if (pending.length) {
        const delay = pending.every(importJobWaitingForProvider) ? cooldownPollInterval : 3000;
        timer = setTimeout(() => void read(true), delay);
      }
    }
    catch (failure) { if (ticket === sequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure); }
    finally { if (ticket === sequence) loading.value = false; }
  }
  const load = () => read();
  async function search(bookId?: string, status?: string, page = 1, pageSize = filters.value.pageSize) {
    const current = filters.value;
    if ((bookId || undefined) === current.bookId && (status || undefined) === current.status && page === current.page && pageSize === current.pageSize) {
      await load();
      return;
    }
    await router.replace({ query: { ...(bookId ? { bookId } : {}), ...(status ? { status } : {}), page: String(page), pageSize: String(pageSize) } });
  }
  watch(() => [session.principalKey, session.workspaceEpoch], () => { stop(); data.value = null; error.value = ""; }, { flush: "sync" });
  watch(() => JSON.stringify([route.query, session.scopeEpoch, session.user?.id]), () => void load(), { immediate: true });
  onUnmounted(stop);
  return { filters, data, loading, error, paused, load, search };
}

export function useImportJob() {
  const api = useQuestionImportJobsApi(), session = useLiveSession(), route = useRoute();
  const id = computed(() => typeof route.params.jobId === "string" ? route.params.jobId : "");
  const job = shallowRef<ImportJob | null>(null), loading = ref(false), saving = ref(false), error = ref(""), notice = ref("");
  const pendingRun = shallowRef<{ requestId: string; action: "retry_failed" | "rematch"; importKeys?: string[] } | null>(null);
  const paused = computed(() => session.checking || !!session.error || !session.user);
  const busy = computed(() => loading.value || saving.value || paused.value);
  let sequence = 0, writeSequence = 0, controller: AbortController | undefined, timer: ReturnType<typeof setTimeout> | undefined;
  let owner = session.principalKey, workspace = session.workspaceEpoch, alive = true;
  const sameOwner = () => alive && owner === session.principalKey && workspace === session.workspaceEpoch;
  function stop() { sequence++; controller?.abort(); if (timer) clearTimeout(timer); loading.value = false; }
  async function read(background = false) {
    stop(); if (paused.value || !sameOwner() || !id.value) return;
    const ticket = sequence, wanted = id.value, abort = new AbortController(); controller = abort;
    if (!background) loading.value = true;
    try {
      const result = await api.get(wanted, abort.signal);
      if (ticket !== sequence || !sameOwner() || wanted !== id.value) return;
      job.value = result;
      if (!pendingRun.value) error.value = "";
      if (importJobShouldPoll(result)) {
        const delay = importJobWaitingForProvider(result) ? cooldownPollInterval : 2500;
        timer = setTimeout(() => void read(true), delay);
      }
    } catch (failure) { if (ticket === sequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = `${job.value ? "草稿已入库，最新进度读取失败。" : ""}${liveErrorMessage(failure)}`; }
    finally { if (ticket === sequence) loading.value = false; }
  }
  const load = () => read();
  async function run(action: "retry_failed" | "rematch", importKeys?: string[], retryOriginal = false) {
    if (busy.value || !job.value || !sameOwner()) return;
    if (pendingRun.value && !retryOriginal) { error.value = "上次匹配请求结果未知，请先读取批次核对，或使用原请求编号重试。"; return; }
    const request = retryOriginal ? pendingRun.value : { requestId: crypto.randomUUID(), action, ...(importKeys ? { importKeys } : {}) };
    if (!request) return;
    const ticket = ++writeSequence, wanted = id.value;
    let unavailable = false;
    saving.value = true; error.value = ""; notice.value = ""; stop();
    try {
      const result = await api.run(wanted, request.requestId, request.action, request.importKeys);
      if (!sameOwner() || ticket !== writeSequence || wanted !== id.value) return;
      pendingRun.value = null; job.value = result.job; notice.value = result.replayed ? "原匹配请求已核对，没有重复发起AI调用。页面显示批次当前状态。" : "匹配请求已受理。新建议不会覆盖题面或已选择的知识点。";
    } catch (failure) {
      if (!sameOwner() || ticket !== writeSequence || wanted !== id.value) return;
      if (failure instanceof LiveApiError && failure.code === "MATCHING_NOT_CONFIGURED") {
        unavailable = true;
        if (job.value) job.value = { ...job.value, matchingAvailable: false };
        pendingRun.value = null;
        error.value = liveErrorMessage(failure);
        return;
      }
      const unknown = failure instanceof StaleSessionError || !(failure instanceof LiveApiError) || failure.status === 0 || failure.status >= 500 || failure.code === "INVALID_RESPONSE";
      if (unknown) { pendingRun.value = request; error.value = "匹配请求结果尚未确认。请读取批次核对，或主动使用原请求重试；不会自动重复调用AI。"; }
      else { pendingRun.value = null; error.value = liveErrorMessage(failure); }
    } finally { if (ticket === writeSequence) { saving.value = false; if (!unavailable && !pendingRun.value && sameOwner() && wanted === id.value) void load(); } }
  }
  watch(() => [session.principalKey, session.workspaceEpoch], () => {
    stop(); writeSequence++; job.value = null; pendingRun.value = null; error.value = ""; notice.value = ""; saving.value = false;
    owner = session.principalKey; workspace = session.workspaceEpoch;
  }, { flush: "sync" });
  watch(id, () => { stop(); writeSequence++; job.value = null; pendingRun.value = null; error.value = ""; notice.value = ""; saving.value = false; }, { flush: "sync" });
  watch(() => JSON.stringify([id.value, session.user?.id, session.scopeEpoch]), () => void load(), { immediate: true });
  onUnmounted(() => { alive = false; stop(); writeSequence++; });
  return { id, job, loading, saving, error, notice, paused, busy, pendingRun, load, run };
}
