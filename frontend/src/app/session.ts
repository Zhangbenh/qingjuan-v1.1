import { defineStore } from "pinia";
import { ref } from "vue";
import type { DemoIdentity } from "../domain/types";
function restore(): DemoIdentity | null {
  try {
    const x = JSON.parse(sessionStorage.getItem("qingjuan-identity") || "null");
    return x &&
      (x.role === "teacher" ||
        (x.role === "student" && typeof x.studentId === "string"))
      ? x
      : null;
  } catch {
    return null;
  }
}
export const useSession = defineStore("session", () => {
  const identity = ref<DemoIdentity | null>(restore()),
    toolsOpen = ref(false);
  function enter(value: DemoIdentity) {
    sessionStorage.setItem("qingjuan-identity", JSON.stringify(value));
    identity.value = value;
  }
  function leave() {
    identity.value = null;
    sessionStorage.removeItem("qingjuan-identity");
  }
  return { identity, toolsOpen, enter, leave };
});
