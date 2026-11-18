import { computed, onUnmounted, ref, shallowRef, watch } from "vue";
import { useKnowledgeApi } from "../knowledge/api";
import type { KnowledgeNode } from "../knowledge/types";
import { useLiveSession } from "../session";
import { liveErrorMessage, StaleSessionError } from "../http";

/** Book metadata is the source of subject/grade choices; no inferred grade or hardcoded book IDs. */
export function useImportBooks() {
  const api = useKnowledgeApi(), session = useLiveSession();
  const catalog = shallowRef<KnowledgeNode[]>([]), loading = ref(false), error = ref("");
  const subject = ref(""), grade = ref<number | undefined>();
  const books = computed(() => catalog.value.filter((n) => n.nodeType === "book" && n.status === "active" && n.effectiveActive));
  const subjects = computed(() => [...new Set(books.value.map((b) => b.subject).filter((s): s is string => !!s))].sort());
  const grades = computed(() => [...new Set(books.value.filter((b) => b.subject === subject.value).map((b) => b.gradeLevel).filter((g): g is number => typeof g === "number"))].sort((a, b) => a - b));
  const choices = computed(() => books.value.filter((b) => b.subject === subject.value && b.gradeLevel === grade.value));
  let sequence = 0, controller: AbortController | undefined;
  async function load() {
    if (!session.user || session.checking || session.error) return;
    controller?.abort(); const abort = new AbortController(); controller = abort; const ticket = ++sequence;
    loading.value = true; error.value = "";
    try { const result = await api.list(abort.signal); if (ticket === sequence) catalog.value = result.items; }
    catch (failure) { if (ticket === sequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure); }
    finally { if (ticket === sequence) loading.value = false; }
  }
  watch(() => [session.principalKey, session.workspaceEpoch], () => { sequence++; controller?.abort(); catalog.value = []; subject.value = ""; grade.value = undefined; }, { flush: "sync" });
  onUnmounted(() => { sequence++; controller?.abort(); });
  return { books, subjects, grades, choices, subject, grade, loading, error, load };
}
