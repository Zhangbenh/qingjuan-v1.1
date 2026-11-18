import { useLiveSession } from "../../session";
import type { LearningStudentPage, StudentAnalysisFilters, StudentFilters, StudentLearningAnalysis } from "./types";
const query = (filters: object) => new URLSearchParams(Object.entries(filters).filter(([, value]) => value !== undefined && value !== "").map(([key, value]) => [key, String(value)])).toString();
export function useStudentLearningApi() {
  const session = useLiveSession();
  return {
    list: (filters: StudentFilters, signal?: AbortSignal) => session.authorizedRequest<LearningStudentPage>(`/teacher/learning/students?${query(filters)}`, { signal }),
    analysis: (studentId: string, filters: StudentAnalysisFilters, signal?: AbortSignal) => session.authorizedRequest<StudentLearningAnalysis>(`/teacher/learning/students/${encodeURIComponent(studentId)}?${query(filters)}`, { signal }),
  };
}
