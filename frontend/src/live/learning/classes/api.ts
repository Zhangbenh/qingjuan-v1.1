import { useLiveSession } from "../../session";
import type { ClassAnalysis } from "../cohort/types";

export function useClassAnalysisApi() {
  const session = useLiveSession();
  return {
    analysis(classId: string, filters: { subject: string; from: string; to: string; pointId?: string }, signal?: AbortSignal) {
      const params = new URLSearchParams({ subject: filters.subject, from: filters.from, to: filters.to });
      if (filters.pointId) params.set("pointId", filters.pointId);
      return session.authorizedRequest<ClassAnalysis>(`/teacher/learning/classes/${encodeURIComponent(classId)}?${params}`, { signal });
    },
  };
}
