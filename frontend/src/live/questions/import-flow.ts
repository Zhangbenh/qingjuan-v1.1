import { computed, onUnmounted, ref, shallowRef, watch } from "vue";
import { onBeforeRouteLeave } from "vue-router";
import { LiveApiError, StaleSessionError, liveErrorMessage } from "../http";
import { useLiveSession } from "../session";
import { validateImportFile, type ImportState } from "./import-types";
import { useQuestionImportJobsApi } from "../question-imports/api";
import type { ImportJobCreated } from "../question-imports/types";

interface ImportSelectionScope { principalKey: string; workspaceEpoch: number }

export function useQuestionImport(openJob: (id: string) => Promise<unknown>) {
  const session = useLiveSession(), jobsApi = useQuestionImportJobsApi();
  const visible = ref(false), state = ref<ImportState>("empty");
  const bookId = ref("");
  const matchingResult = shallowRef<ImportJobCreated | null>(null);
  const rawFile = shallowRef<File | null>(null);
  const error = ref(""), fieldErrors = shallowRef<NonNullable<LiveApiError["fieldErrors"]>>([]);
  const navigationError = ref("");
  const paused = computed(() => session.checking || !!session.error || !session.user);
  const submitting = computed(() => state.value === "submitting");
  let alive = true, sequence = 0, submittedBookId = "";
  let owner = session.principalKey, workspace = session.workspaceEpoch;
  const sameOwner = () => alive && owner === session.principalKey && workspace === session.workspaceEpoch;

  function clear() {
    sequence++; rawFile.value = null; matchingResult.value = null; submittedBookId = "";
    state.value = "empty"; error.value = ""; fieldErrors.value = []; navigationError.value = "";
  }
  // A focus check invalidates requests but preserves the same teacher's in-memory file.
  // Only a confirmed principal/workspace change discards that file and any receipt.
  watch(() => [session.principalKey, session.workspaceEpoch], () => {
    if (owner === session.principalKey && workspace === session.workspaceEpoch) return;
    clear(); visible.value = false; bookId.value = ""; owner = session.principalKey; workspace = session.workspaceEpoch;
  }, { flush: "sync" });

  function open() { if (!paused.value && session.user?.role === "teacher") visible.value = true; }
  function close() { if (!submitting.value) visible.value = false; }
  function beginSelection(): ImportSelectionScope | null {
    if (!visible.value || paused.value || submitting.value || state.value === "unknown" || !sameOwner() || session.user?.role !== "teacher" || !owner) return null;
    return { principalKey: owner, workspaceEpoch: workspace };
  }
  function select(file: File, pickerScope?: ImportSelectionScope | null) {
    if (!visible.value || submitting.value || state.value === "unknown" || !sameOwner() || !owner?.endsWith(":teacher")) return false;
    if (pickerScope && (pickerScope.principalKey !== owner || pickerScope.workspaceEpoch !== workspace)) return false;
    // Closing the native picker focuses the window and starts /me verification.
    // Receive that already-open picker's file locally; POST remains paused until
    // the same identity is verified. A changed workspace invalidates its scope.
    if (paused.value && !pickerScope) return false;
    const problem = validateImportFile(file);
    if (problem) { error.value = problem; return false; }
    clear(); rawFile.value = file; state.value = "selected"; return true;
  }
  function reset() { if (!submitting.value && state.value !== "unknown") clear(); }
  async function submit() {
    if (submitting.value || matchingResult.value || !rawFile.value || paused.value || !sameOwner()) return;
    const wantedBook = state.value === "unknown" ? submittedBookId : bookId.value;
    if (!wantedBook) { error.value = "请先选择学科、年级和册书。"; return; }
    submittedBookId = wantedBook;
    const file = rawFile.value, ticket = ++sequence;
    state.value = "submitting"; error.value = ""; fieldErrors.value = [];
    let result: ImportJobCreated;
    try {
      result = await jobsApi.create(file, wantedBook);
    } catch (failure) {
      if (!sameOwner() || ticket !== sequence) return;
      const unknown = failure instanceof StaleSessionError || !(failure instanceof LiveApiError) ||
        failure.status === 0 || failure.status >= 500 || failure.code === "INVALID_RESPONSE";
      state.value = unknown ? "unknown" : "failed";
      fieldErrors.value = failure instanceof LiveApiError ? failure.fieldErrors ?? [] : [];
      error.value = unknown
        ? "导入结果尚未确认，原ZIP已保留在本页。请核验当前身份后，点击“重试原导入包”；系统会按原包编号核对，不能改包后重试。"
        : liveErrorMessage(failure);
      return;
    }
    if (!sameOwner() || ticket !== sequence) return;
    matchingResult.value = result; state.value = "success";
    // Navigation is separate from the committed write.
    try { await openJob(result.job.id); } catch {
      if (sameOwner() && ticket === sequence) navigationError.value = "导入批次已创建，点击“进入批次校对”打开。";
    }
  }
  onBeforeRouteLeave(() => {
    if (!submitting.value) return true;
    error.value = "导入请求仍在处理中，请等待结果。离开页面不会撤销服务器的导入。";
    return false;
  });
  const beforeUnload = (event: BeforeUnloadEvent) => {
    if (submitting.value || state.value === "unknown") { event.preventDefault(); event.returnValue = ""; }
  };
  if (typeof window !== "undefined") window.addEventListener("beforeunload", beforeUnload);
  onUnmounted(() => { alive = false; clear(); if (typeof window !== "undefined") window.removeEventListener("beforeunload", beforeUnload); });
  return { visible, state, bookId, matchingResult, rawFile, error, fieldErrors, navigationError, paused, submitting, open, close, beginSelection, select, reset, submit };
}
