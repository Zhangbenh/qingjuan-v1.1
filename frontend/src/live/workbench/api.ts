import { useLiveSession } from "../session";
import { WORKBENCH_LIMIT, type TeacherDashboard } from "./types";

export function useWorkbenchApi() {
  const session = useLiveSession();
  return {
    get: (signal?: AbortSignal) => session.authorizedRequest<TeacherDashboard>(`/teacher/dashboard?recentLimit=${WORKBENCH_LIMIT}&pendingLimit=${WORKBENCH_LIMIT}`, { signal }),
  };
}
