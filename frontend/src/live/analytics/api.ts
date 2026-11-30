import { useLiveSession } from "../session";
import type { AnalysisLocation, QuestionRespondentFilters, QuestionRespondentsPage, TaskAnalysis, TaskResultsPage } from "./types";
export function useAnalyticsApi() {
  const session = useLiveSession();
  const query = (location: AnalysisLocation, matrix: boolean) => new URLSearchParams({ ...(location.classId ? { classId: location.classId } : {}), ...(matrix ? { page: String(location.page), pageSize: String(location.pageSize) } : {}) });
  return {
    analysis: (taskId: string, location: AnalysisLocation, signal?: AbortSignal) => session.authorizedRequest<TaskAnalysis>(`/teacher/tasks/${encodeURIComponent(taskId)}/analysis?${query(location, false)}`, { signal }),
    results: (taskId: string, location: AnalysisLocation, signal?: AbortSignal) => session.authorizedRequest<TaskResultsPage>(`/teacher/tasks/${encodeURIComponent(taskId)}/results?${query(location, true)}`, { signal }),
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
