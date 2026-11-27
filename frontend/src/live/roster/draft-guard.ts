import { inject, onUnmounted, ref, type InjectionKey, type Ref } from "vue";
import { onBeforeRouteLeave, type RouteLocationNormalized } from "vue-router";
import { useUnsavedDecision } from "../../shared/composables/useUnsavedDecision";
import { useLiveSession } from "../session";
export const registerExitCheck: InjectionKey<(check: () => Promise<boolean>) => () => void> = Symbol("live-exit-check");
export function useDraftGuard(dirty: Readonly<Ref<boolean>>, saving: Readonly<Ref<boolean>>, save: () => Promise<boolean>, discard: () => void,
  keepsWorkspace?: (target: RouteLocationNormalized) => boolean) {
  const session = useLiveSession();
  const owner = session.principalKey;
  const decision = useUnsavedDecision();
  let pending: Promise<boolean> | null = null;
  const pendingState = ref(false);
  async function decide() {
    if (session.principalKey !== owner) { discard(); return true; }
    if (saving.value) return false;
    if (!dirty.value) { discard(); return true; }
    if (session.checking || session.error) return false;
    const answer = await decision.request();
    if (answer === "cancel") return false;
    if (answer === "discard") { discard(); return true; }
    return save();
  }
  function allow() {
    if (session.principalKey !== owner) return decide();
    if (!pending) { pendingState.value = true; pending = decide().finally(() => { pending = null; pendingState.value = false; }); }
    return pending;
  }
  const unregister = inject(registerExitCheck, undefined)?.(allow);
  const onUnload = (event: BeforeUnloadEvent) => { if (dirty.value) { event.preventDefault(); event.returnValue = ""; } };
  window.addEventListener("beforeunload", onUnload);
  onBeforeRouteLeave((target) => keepsWorkspace?.(target) || allow());
  onUnmounted(() => { unregister?.(); window.removeEventListener("beforeunload", onUnload); decision.settle("cancel"); });
  return { ...decision, allow, pending: pendingState };
}
