import { computed, onScopeDispose, ref, shallowRef, watch } from "vue";
import { onBeforeRouteLeave, useRoute, useRouter } from "vue-router";
import { useLiveSession } from "../session";
import { LiveApiError, liveErrorMessage, StaleSessionError } from "../http";
import { useKnowledgeApi } from "../knowledge/api";
import type { KnowledgeNode } from "../knowledge/types";
import { validKnowledgeId } from "../knowledge/types";
import { useRecognitionApi } from "./api";
import { validateRecognitionImages } from "./model";
import { clearPendingRun, readPendingRun, savePendingRun } from "./pending-run";
import type { RecognitionJob, RecognitionPage } from "./types";

export function useRecognitionWorkspace() {
  const route = useRoute(), router = useRouter(), session = useLiveSession(), api = useRecognitionApi(), knowledge = useKnowledgeApi();
  const id = computed(() => typeof route.params.recognitionId === "string" ? route.params.recognitionId : "");
  const pageNumber = computed(() => typeof route.query.page === "string" && /^[1-9][0-9]*$/.test(route.query.page) ? Number(route.query.page) : 1);
  const data = shallowRef<RecognitionPage | null>(null), job = shallowRef<RecognitionJob | null>(null), books = shallowRef<KnowledgeNode[]>([]);
  const files = shallowRef<File[]>([]), bookId = ref(""), loading = ref(false), submitting = ref(false), validating = ref(false), error = ref(""), selectionError = ref(""), notice = ref(""), pendingId = ref("");
  const owner = session.principalKey, ownerInvalid = ref(false);
  // A file chooser may deliver change after focus has started a same-user check.
  // Accept local files in that window; network writes still require paused=false.
  const selectionBlocked = computed(() => !owner || ownerInvalid.value || session.principalKey !== owner);
  const paused = computed(() => session.checking || !!session.error || !session.user || selectionBlocked.value);
  const service = computed(() => job.value?.service ?? data.value?.service), selectedBook = computed(() => books.value.find((b) => b.id === bookId.value));
  const storageKey = `qingjuan-recognition-request-v1:${owner}`;
  let alive = true, navigating = false, seq = 0, selectionSeq = 0, controller: AbortController | undefined, timer: ReturnType<typeof setTimeout> | undefined;
  function validOwner() { return alive && !selectionBlocked.value; }
  function clearPending() { pendingId.value = ""; try { sessionStorage.removeItem(storageKey); } catch { /* no credentials stored */ } }
  try { const restored = sessionStorage.getItem(storageKey); if (validKnowledgeId(restored)) pendingId.value = restored; } catch { /* recover by list */ }
  function schedule() {
    if (timer) clearTimeout(timer);
    const active = id.value ? job.value && ["queued", "running"].includes(job.value.status) : data.value?.items.some((x) => ["queued", "running"].includes(x.status));
    if (active && !paused.value && typeof document !== "undefined" && document.visibilityState === "visible") timer = setTimeout(() => void load(), 3000);
  }
  async function load() {
    if (paused.value) return;
    controller?.abort(); const abort = new AbortController(); controller = abort; const ticket = ++seq;
    loading.value = true; error.value = "";
    try {
      if (id.value) { const result = await api.get(id.value, abort.signal); if (validOwner() && ticket === seq) job.value = result; }
      else { const result = await api.list({ page: pageNumber.value, pageSize: 20 }, abort.signal); if (validOwner() && ticket === seq) data.value = result; }
    } catch (failure) { if (validOwner() && ticket === seq && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure); }
    finally { if (ticket === seq) { loading.value = false; schedule(); } }
  }
  async function loadBooks() {
    if (paused.value || id.value) return;
    try { const result = await knowledge.list(); if (validOwner()) books.value = result.items.filter((n) => n.nodeType === "book" && n.effectiveActive); }
    catch (failure) { if (validOwner() && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure); }
  }
  async function select(next: File[]) {
    if (submitting.value || !validOwner()) return false;
    const ticket = ++selectionSeq;
    validating.value = true; selectionError.value = "";
    try {
      await validateRecognitionImages(next);
      if (!validOwner() || ticket !== selectionSeq) return false;
      files.value = next;
      return true;
    } catch (failure) {
      if (validOwner() && ticket === selectionSeq) { files.value = []; selectionError.value = liveErrorMessage(failure); }
      return false;
    } finally { if (ticket === selectionSeq) validating.value = false; }
  }
  async function create() {
    if (submitting.value || validating.value || paused.value || !selectedBook.value || !files.value.length || service.value?.configured !== true) return;
    const request = pendingId.value || crypto.randomUUID();
    try { sessionStorage.setItem(storageKey, request); pendingId.value = request; }
    catch { error.value = "浏览器无法保存待核对请求编号，本次没有发送，请检查标签页存储设置。"; return; }
    submitting.value = true; error.value = ""; notice.value = "";
    try {
      const result = await api.create(files.value, request, selectedBook.value.subject!, selectedBook.value.id);
      if (!validOwner()) return;
      job.value = result;
      navigating = true;
      await router.push(`/live/teacher/questions/recognitions/${result.id}`);
      clearPending(); files.value = [];
    } catch (failure) {
      if (!validOwner() || failure instanceof StaleSessionError) return;
      const unknown = !(failure instanceof LiveApiError) || failure.status >= 500 || failure.status === 0 || failure.code === "INVALID_RESPONSE";
      error.value = unknown ? "创建结果尚未确认。请求编号与原图仍保留，请先核对上次请求；不要重新创建新任务。" : liveErrorMessage(failure);
      if (!unknown && failure instanceof LiveApiError && failure.status !== 409) clearPending();
    } finally { navigating = false; submitting.value = false; }
  }
  async function checkPending() {
    if (!pendingId.value || paused.value || submitting.value) return;
    submitting.value = true; error.value = "";
    try {
      const result = await api.list({ requestId: pendingId.value, page: 1, pageSize: 20 });
      if (!validOwner()) return;
      if (result.items[0]) { const found = result.items[0]; navigating = true; await router.push(`/live/teacher/questions/recognitions/${found.id}`); clearPending(); }
      else notice.value = "暂未查到该请求。可重新选择相同原图，保留原编号主动重试；查询不到不代表原操作已失败。";
    } catch (failure) { if (validOwner() && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure); }
    finally { navigating = false; submitting.value = false; }
  }
  async function run(mode: "retry_failed" | "recognize" | "knowledge" | "quality", itemKeys?: string[]) {
    if (!job.value || submitting.value || paused.value || service.value?.configured !== true) return;
    submitting.value = true; error.value = "";
    const current = job.value;
    const previous = readPendingRun(owner, current.id);
    if (previous && (previous.mode !== mode || JSON.stringify(previous.itemKeys ?? []) !== JSON.stringify(itemKeys ?? []))) { error.value = "仍有一个运行请求待核对，请先用原操作和原图片重试核对，勿改发其他识别请求。"; submitting.value = false; return; }
    const command = previous ?? { requestId: crypto.randomUUID(), mode, expectedUpdatedAt: current.updatedAt, ...(itemKeys ? { itemKeys } : {}) };
    try { savePendingRun(owner, current.id, command); const result = await api.run(current.id, command.requestId, command.mode, command.expectedUpdatedAt, command.itemKeys); if (validOwner()) { clearPendingRun(owner, current.id); job.value = result; notice.value = mode === "retry_failed" ? "失败项已排队重试。" : "新建议已排队，现有题目和人工输入不会被覆盖。"; schedule(); } }
    catch (failure) { if (validOwner() && !(failure instanceof StaleSessionError)) { const rejected = failure instanceof LiveApiError && failure.status >= 400 && failure.status < 500; if (rejected) clearPendingRun(owner, current.id); error.value = rejected ? liveErrorMessage(failure) : `${liveErrorMessage(failure)}请求编号已保留；若重试将只核对原请求，不创建新的计费识别。`; } }
    finally { submitting.value = false; }
  }
  function page(value: number) { return router.replace({ path: "/live/teacher/questions/recognitions", query: { page: String(value) } }); }
  function visibility() { if (typeof document !== "undefined" && document.visibilityState === "visible") void load(); else if (timer) clearTimeout(timer); }
  watch(() => session.principalKey, (principal) => {
    if (principal !== owner) {
      ownerInvalid.value = true;
      selectionSeq++;
      validating.value = false;
      files.value = [];
      selectionError.value = "";
    }
  }, { flush: "sync" });
  watch(() => [id.value, pageNumber.value, session.scopeEpoch, session.principalKey, session.checking, session.error, session.user?.id], () => {
    if (!validOwner()) { controller?.abort(); files.value = []; job.value = null; data.value = null; if (timer) clearTimeout(timer); return; }
    if (job.value && job.value.id !== id.value) job.value = null;
    void load(); void loadBooks();
  }, { immediate: true });
  onBeforeRouteLeave(() => navigating || !submitting.value);
  if (typeof document !== "undefined") document.addEventListener("visibilitychange", visibility);
  onScopeDispose(() => { alive = false; ownerInvalid.value = true; seq++; selectionSeq++; validating.value = false; controller?.abort(); if (timer) clearTimeout(timer); files.value = []; selectionError.value = ""; if (typeof document !== "undefined") document.removeEventListener("visibilitychange", visibility); });
  return { route, id, pageNumber, data, job, books, files, bookId, selectedBook, loading, submitting, validating, error, selectionError, notice, pendingId, paused, selectionBlocked, service, load, select, create, checkPending, run, page };
}
