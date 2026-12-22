import { useLiveSession } from "../../session";
import type { StudentLeaderboards, TeacherLeaderboardQuery, TeacherLeaderboards } from "./types";

export function useTeacherLeaderboardApi() {
  const session = useLiveSession();
  return {
    read(query: TeacherLeaderboardQuery, signal?: AbortSignal) {
      const params = new URLSearchParams({ scope: query.scope, days: query.days, limit: "10" });
      if (query.subject) params.set("subject", query.subject);
      if (query.scope === "class" && query.classId) params.set("classId", query.classId);
      if (query.scope === "grade" && query.gradeLevel) params.set("gradeLevel", String(query.gradeLevel));
      return session.authorizedRequest<TeacherLeaderboards>(`/teacher/learning/leaderboards?${params}`, { signal });
    },
  };
}

export function useStudentLeaderboardApi() {
  const session = useLiveSession();
  return {
    read(filters: { subject?: string; days?: string; limit?: string } = {}, signal?: AbortSignal) {
      const params = new URLSearchParams({ days: filters.days ?? "90", limit: filters.limit ?? "5" });
      if (filters.subject) params.set("subject", filters.subject);
      return session.authorizedRequest<StudentLeaderboards>(`/student/leaderboards?${params}`, { signal });
    },
  };
}
