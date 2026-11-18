import { computed, inject, onUnmounted, ref, shallowRef, watch, type InjectionKey, type Ref } from "vue";
import { useRoute } from "vue-router";
import { ElMessageBox } from "element-plus";
import { useLiveSession } from "../session";
import { LiveApiError, StaleSessionError, liveErrorMessage } from "../http";
import { mayHaveWritten } from "../questions/model";
import { usePaperApi } from "../papers/api";
import { assertPaperDetail, draftFromPaper } from "../papers/model";
import type { PaperDetail } from "../papers/types";
import { useTaskApi } from "./api";
import { assertClosed, assertTaskDetail } from "./model";
import { useTaskClock } from "./timing";
import type { TaskAvailability, TaskDetail } from "./types";
export interface TaskContext { task: Readonly<Ref<TaskDetail | null>>; load: () => Promise<void>; availability: Readonly<Ref<TaskAvailability | null>> }
export const taskContext: InjectionKey<TaskContext> = Symbol("live-task-context");
export function useTaskContext() { const context = inject(taskContext); if (!context) throw new Error("缺少当前任务上下文"); return context; }
export function useTaskDetail() {
  const route = useRoute(), session = useLiveSession(), api = useTaskApi(), papers = usePaperApi();
  const task = shallowRef<TaskDetail | null>(null), loading = ref(false), error = ref(""), notice = ref(""), closing = ref(false), closeUncertain = ref(false);
  const preview = ref(false), previewPage = ref(1), previewLoading = ref(false), previewError = ref(""), fullPaper = shallowRef<PaperDetail | null>(null);
  const previewDraft = computed(() => fullPaper.value ? draftFromPaper(fullPaper.value) : null);
  const clock = useTaskClock(() => task.value ? [task.value.opensAt, task.value.closesAt].filter((value): value is string => value !== null) : [], load);
  const availability = computed(() => task.value ? clock.availability(task.value) : null);
  let sequence = 0, previewSequence = 0, controller: AbortController | undefined, previewController: AbortController | undefined, closePending = false;
  async function load() {
    if (!session.user || session.checking || session.error) return;
    controller?.abort(); const abort = new AbortController(); controller = abort; const ticket = ++sequence, id = String(route.params.taskId);
    if (task.value?.taskId !== id) { task.value = null; closeUncertain.value = false; fullPaper.value = null; preview.value = false; notice.value = ""; }
    loading.value = true; error.value = "";
    try { const result = await api.get(id, abort.signal); assertTaskDetail(result, id, session.user.id); if (ticket === sequence) { task.value = result; clock.sync(result.serverNow); closeUncertain.value = false; } }
    catch (failure) { if (ticket === sequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) { error.value = liveErrorMessage(failure); if (failure instanceof LiveApiError && ["FORBIDDEN", "RESOURCE_NOT_FOUND"].includes(failure.code)) { task.value = null; fullPaper.value = null; preview.value = false; } } }
    finally { if (ticket === sequence) loading.value = false; }
  }
  async function closeTask() {
    if (closePending || !task.value || task.value.status !== "open" || closing.value || loading.value || closeUncertain.value) return;
    closePending = true; const id = task.value.taskId;
    try {
      try { await ElMessageBox.confirm("此操作结束全部接收班级的任务。服务器先收取结束时已自然到期的答卷，其余未交草稿保留。结束后不再接受开始、保存或新提交；已交作答仍可阅卷，任务不能重新开放。", "结束整个任务（全部班级）", { confirmButtonText: "确认结束", cancelButtonText: "继续收卷", type: "warning", closeOnClickModal: false }); } catch { return; }
      if (task.value?.taskId !== id || session.checking || session.error) return;
      closing.value = true; error.value = "";
      try {
        const result = await api.close(id); assertClosed(result, id);
        if (task.value?.taskId !== id) return;
        task.value = { ...task.value, status: "closed", availability: "closed", closedAt: result.closedAt };
        notice.value = "整个任务已结束，原接收名单和历史记录保留。";
        await load(); if (error.value) error.value = `任务已结束，进度刷新失败。${error.value}请只重读。`;
      } catch (failure) { if (task.value?.taskId === id) { error.value = liveErrorMessage(failure); if (mayHaveWritten(failure)) { closeUncertain.value = true; error.value = "结束结果尚未确认，请先刷新任务核对。核对后若任务尚未结束，再主动结束，不会自动重发。"; } } }
      finally { closing.value = false; }
    } finally { closePending = false; }
  }
  async function loadPreview() {
    const current = task.value; if (!current || !preview.value || !session.user || session.checking || session.error) return;
    previewController?.abort(); const abort = new AbortController(); previewController = abort; const ticket = ++previewSequence;
    previewLoading.value = true; previewError.value = ""; fullPaper.value = null;
    try {
      const result = await papers.get(current.paperId, abort.signal); assertPaperDetail(result);
      if (result.id !== current.paperId || result.createdBy !== session.user.id || !["locked", "archived"].includes(result.status) || result.questionCount !== current.questions.length || result.items.some((item, i) => item.paperItemId !== current.questions[i]?.paperItemId || item.score !== current.questions[i]?.score || item.order !== current.questions[i]?.order)) throw new LiveApiError(200, "INVALID_RESPONSE", "任务与试卷内容不匹配，请停止预览并重新核对。");
      if (ticket === previewSequence && task.value?.taskId === current.taskId) fullPaper.value = result;
    } catch (failure) { if (ticket === previewSequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) previewError.value = liveErrorMessage(failure); }
    finally { if (ticket === previewSequence) previewLoading.value = false; }
  }
  watch(() => JSON.stringify([route.params.taskId, session.user?.id, session.scopeEpoch]), load, { immediate: true });
  watch(() => JSON.stringify([preview.value, session.user?.id, session.scopeEpoch]), () => { if (preview.value) void loadPreview(); else { previewSequence++; previewController?.abort(); fullPaper.value = null; } });
  onUnmounted(() => { sequence++; previewSequence++; controller?.abort(); previewController?.abort(); });
  return { route, task, availability, loading, error, notice, closing, closeUncertain, load, closeTask, preview, previewPage, previewLoading, previewError, previewDraft, loadPreview };
}
