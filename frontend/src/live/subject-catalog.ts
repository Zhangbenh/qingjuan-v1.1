import { liveErrorMessage } from "./http";
import { useLiveSession } from "./session";
import { subjects, subjectsError, subjectsLoading } from "./subjects";

let loadedKey = "";
let pending: Promise<void> | null = null;

export function useSubjectCatalog() {
  const session = useLiveSession();

  async function load() {
    const next = session.principalKey ?? "";
    if (!next || session.user?.role !== "teacher") return;
    if (loadedKey === next && subjects.value.length) return;
    if (pending && loadedKey === next) return pending;
    loadedKey = next;
    const ticket = next;
    subjectsLoading.value = true;
    subjectsError.value = "";
    const run = (async () => {
      try {
        const result = await session.authorizedRequest<{ subjects: unknown }>("/teacher/subjects");
        if (loadedKey !== ticket) return;
        const list = result.subjects;
        if (!Array.isArray(list) || list.some((item) => typeof item !== "string" || !item.trim())) {
          throw new Error("学科列表不完整，请稍后重试。");
        }
        subjects.value = list;
      } catch (failure) {
        if (loadedKey !== ticket) return;
        subjects.value = [];
        loadedKey = "";
        subjectsError.value = liveErrorMessage(failure);
      } finally {
        pending = null;
        if (loadedKey === ticket || loadedKey === "") subjectsLoading.value = false;
      }
    })();
    pending = run;
    return run;
  }

  return { subjects, loading: subjectsLoading, error: subjectsError, load };
}
