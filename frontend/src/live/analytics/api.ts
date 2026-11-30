import { useLiveSession } from "../session";
import type { AnalysisLocation, QuestionRespondentFilters, QuestionRespondentsPage, StudentResultsFilters, TaskAnalysis, TaskResultsPage } from "./types";
export function useAnalyticsApi() {
  const session = useLiveSession();
  const scope = (classId?: string): Record<string, string> => classId ? { classId } : {};
  return {
    analysis: (taskId: string, location: AnalysisLocation, signal?: AbortSignal) => session.authorizedRequest<TaskAnalysis>(`/teacher/tasks/${encodeURIComponent(taskId)}/analysis?${new URLSearchParams(scope(location.classId))}`, { signal }),
    results(taskId: string, filters: StudentResultsFilters, signal?: AbortSignal) {
      const { classId, page, pageSize, sort } = filters;
      const query = new URLSearchParams({
        ...scope(classId), page: String(page), pageSize: String(pageSize),
        ...(sort && sort !== "number" ? { sort } : {}),
      });
      return session.authorizedRequest<TaskResultsPage>(`/teacher/tasks/${encodeURIComponent(taskId)}/results?${query}`, { signal });
    },
    respondents(taskId: string, paperItemId: string, filters: QuestionRespondentFilters, signal?: AbortSignal) {
      const parameters = new URLSearchParams({
        group: filters.group,
        ...(filters.group === "option" ? { optionId: filters.optionId } : {}),
        ...(filters.classId ? { classId: filters.classId } : {}),
        page: String(filters.page),
        pageSize: String(filters.pageSize),
      });
      return session.authorizedRequest<QuestionRespondentsPage>(`/teacher/tasks/${encodeURIComponent(taskId)}/analysis/questions/${encodeURIComponent(paperItemId)}/respondents?${parameters}`, { signal });
    },
  };
}
