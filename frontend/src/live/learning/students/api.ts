import { useLiveSession } from "../../session";
import type { LearningStudentClassPage, StudentAnalysisFilters, StudentFilters, StudentLearningAnalysis, StudentPointAnswerFilters, StudentPointAnswerPage } from "./types";
const query = (filters: object) => new URLSearchParams(Object.entries(filters).filter(([, value]) => value !== undefined && value !== "").map(([key, value]) => [key, String(value)])).toString();
export function useStudentLearningApi() {
  const session = useLiveSession();
  return {
    list: (filters: StudentFilters, signal?: AbortSignal) => session.authorizedRequest<LearningStudentClassPage>(`/teacher/learning/students?${query({ ...filters, view: "classes", gradeScope: filters.gradeLevel || filters.gradeScope !== "teaching" ? undefined : filters.gradeScope })}`, { signal }),
    analysis: (studentId: string, filters: StudentAnalysisFilters, signal?: AbortSignal) => session.authorizedRequest<StudentLearningAnalysis>(`/teacher/learning/students/${encodeURIComponent(studentId)}?${query({ ...filters, includeRecent: true, includeRecentLossPoints: true })}`, { signal }),
    pointAnswers: (studentId: string, pointId: string, filters: StudentPointAnswerFilters, signal?: AbortSignal) =>
      session.authorizedRequest<StudentPointAnswerPage>(
        `/teacher/learning/students/${encodeURIComponent(studentId)}/knowledge/${encodeURIComponent(pointId)}/answers?${query(filters)}`,
        { signal },
      ),
  };
}
