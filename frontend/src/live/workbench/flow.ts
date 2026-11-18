import { computed, onScopeDispose, ref, shallowRef, watch } from "vue";
import { liveErrorMessage, StaleSessionError } from "../http";
import { useLiveSession } from "../session";
import { useTaskClock } from "../tasks/timing";
import { useWorkbenchApi } from "./api";
import { assertDashboard } from "./model";
import type { TeacherDashboard } from "./types";

export function useWorkbench() {
  const session = useLiveSession(), api = useWorkbenchApi();
  const owner = session.principalKey, actorId = session.user?.id, workspace = session.workspaceEpoch;
  const data = shallowRef<TeacherDashboard | null>(null), loading = ref(false), error = ref("");
  const teacherName = ref(session.user?.name ?? "");
  let alive = true, sequence = 0, controller: AbortController | undefined;
  const sameOwner = () => alive && !!owner && session.principalKey === owner && session.workspaceEpoch === workspace && session.user?.id === actorId && session.user?.role === "teacher" && !session.checking && !session.error;
  const tasks = computed(() => [...(data.value?.pendingTasks ?? []), ...(data.value?.recentTasks ?? [])]);
  const clock = useTaskClock(() => tasks.value.flatMap(task => [task.opensAt, task.closesAt].filter((value): value is string => value !== null)), load);

  async function load() {
    if (!sameOwner()) return;
    const epoch = session.scopeEpoch, ticket = ++sequence;
    controller?.abort(); const abort = new AbortController(); controller = abort;
    loading.value = true; error.value = "";
    try {
      const result = await api.get(abort.signal); assertDashboard(result);
      if (ticket !== sequence || epoch !== session.scopeEpoch || !sameOwner()) return;
      data.value = result; teacherName.value = session.user!.name; clock.sync(result.asOf);
    } catch (failure) {
      if (ticket === sequence && epoch === session.scopeEpoch && sameOwner() && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure);
    } finally { if (ticket === sequence) loading.value = false; }
  }
  function clear() { sequence++; controller?.abort(); data.value = null; teacherName.value = ""; error.value = ""; loading.value = false; }
  watch(() => [session.principalKey, session.workspaceEpoch], () => { if (session.principalKey !== owner || session.workspaceEpoch !== workspace) clear(); });
  watch(() => JSON.stringify([session.principalKey, session.scopeEpoch, session.workspaceEpoch, session.checking, session.error]), load, { immediate: true });
  onScopeDispose(() => { alive = false; clear(); });
  return { data, teacherName, loading, error, load, availability: clock.availability };
}
