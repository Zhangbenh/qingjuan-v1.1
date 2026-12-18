import { useLiveSession } from "../../session";
import type { GradeAnalysis } from "../cohort/types";

export function useGradeAnalysisApi() {
  const session = useLiveSession();
  return {
    analysis(gradeLevel: number, filters: { schoolYear: string; subject: string; from: string; to: string; commonPapersOnly: boolean }, signal?: AbortSignal) {
      const params = new URLSearchParams({
        schoolYear: filters.schoolYear,
        subject: filters.subject,
        from: filters.from,
        to: filters.to,
        commonPapersOnly: filters.commonPapersOnly ? "true" : "false",
      });
      return session.authorizedRequest<GradeAnalysis>(`/teacher/learning/grades/${gradeLevel}?${params}`, { signal });
    },
  };
}
