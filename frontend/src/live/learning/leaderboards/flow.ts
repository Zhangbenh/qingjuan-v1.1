import { onScopeDispose, reactive, ref, shallowRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { liveErrorMessage, StaleSessionError } from "../../http";
import { useLiveSession } from "../../session";
import { useTeacherLeaderboardApi } from "./api";
import { assertTeacherLeaderboards } from "./model";
import type { TeacherLeaderboardQuery, TeacherLeaderboards } from "./types";

const daysOf = (value: unknown): TeacherLeaderboardQuery["days"] =>
  value === "30" || value === "all" ? value : "90";

export function useTeacherLeaderboards() {
  const session = useLiveSession();
  const route = useRoute();
  const router = useRouter();
  const api = useTeacherLeaderboardApi();
  const owner = session.principalKey;
  const actorId = session.user?.id;
  const workspace = session.workspaceEpoch;
  const data = shallowRef<TeacherLeaderboards | null>(null);
  const loading = ref(false);
  const error = ref("");
  const form = reactive<TeacherLeaderboardQuery>({
    subject: "",
    scope: "class",
    classId: "",
    gradeLevel: 0,
    days: "90",
  });
  let alive = true;
  let sequence = 0;
  let controller: AbortController | undefined;
  const sameOwner = () =>
    alive &&
    !!owner &&
    session.principalKey === owner &&
    session.workspaceEpoch === workspace &&
    session.user?.id === actorId &&
    session.user?.role === "teacher" &&
    !session.checking &&
    !session.error;

  function readQuery(): TeacherLeaderboardQuery {
    return {
      subject: typeof route.query.subject === "string" ? route.query.subject : "",
      scope: route.query.scope === "grade" ? "grade" : "class",
      classId: typeof route.query.classId === "string" ? route.query.classId : "",
      gradeLevel: typeof route.query.gradeLevel === "string" ? Number(route.query.gradeLevel) || 0 : 0,
      days: daysOf(route.query.days),
    };
  }

  watch(
    () => JSON.stringify(readQuery()),
    () => Object.assign(form, readQuery()),
    { immediate: true },
  );

  function clear() {
    sequence++;
    controller?.abort();
    data.value = null;
    loading.value = false;
    error.value = "";
  }

  async function load() {
    if (!sameOwner()) return;
    controller?.abort();
    const ticket = ++sequence;
    const abort = new AbortController();
    controller = abort;
    loading.value = true;
    error.value = "";
    try {
      const result = await api.read(readQuery(), abort.signal);
      assertTeacherLeaderboards(result);
      if (ticket !== sequence || !sameOwner()) return;
      data.value = result;
      if (!route.query.classId && result.scope.classId && result.scope.scope === "class") {
        await router.replace({
          query: {
            ...route.query,
            classId: result.scope.classId,
            scope: "class",
            days: readQuery().days,
          },
        });
      } else if (
        result.scope.scope === "grade" &&
        !route.query.gradeLevel &&
        result.scope.gradeLevel
      ) {
        await router.replace({
          query: {
            ...route.query,
            scope: "grade",
            gradeLevel: String(result.scope.gradeLevel),
            days: readQuery().days,
          },
        });
      }
    } catch (failure) {
      if (ticket === sequence && sameOwner() && !abort.signal.aborted && !(failure instanceof StaleSessionError)) {
        error.value = liveErrorMessage(failure);
      }
    } finally {
      if (ticket === sequence) loading.value = false;
    }
  }

  function search() {
    return router.push({
      query: {
        subject: form.subject || undefined,
        scope: form.scope,
        classId: form.scope === "class" ? form.classId || undefined : undefined,
        gradeLevel: form.scope === "grade" && form.gradeLevel ? String(form.gradeLevel) : undefined,
        days: form.days,
      },
    });
  }

  onScopeDispose(() => {
    alive = false;
    controller?.abort();
  });
  watch(
    () => [route.query.subject, route.query.scope, route.query.classId, route.query.gradeLevel, route.query.days, session.scopeEpoch, owner] as const,
    () => {
      if (sameOwner()) void load();
      else clear();
    },
    { immediate: true },
  );

  return { data, loading, error, form, search, load };
}
