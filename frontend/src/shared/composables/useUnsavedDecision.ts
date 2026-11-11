import { ref } from "vue";
export function useUnsavedDecision() {
  const visible = ref(false);
  let resolve: ((v: "save" | "discard" | "cancel") => void) | undefined;
  function request() {
    visible.value = true;
    return new Promise<"save" | "discard" | "cancel">((r) => (resolve = r));
  }
  function settle(value: "save" | "discard" | "cancel") {
    visible.value = false;
    resolve?.(value);
    resolve = undefined;
  }
  return { visible, request, settle };
}
