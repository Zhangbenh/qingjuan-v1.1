import { beijingDay, dateRange } from "../students/location";
import { withReturnTo, type ReturnToTarget } from "../../navigation/return-to";
import type { TeacherLeaderboardQuery } from "./types";

const day = 86_400_000;

/** Match backend leaderboards `date_window`: Beijing calendar days, inclusive of today. */
export function leaderboardAnalysisRange(days: TeacherLeaderboardQuery["days"] | string, serverTime: string): { from: string; to: string } | undefined {
  if (days !== "30" && days !== "90") return;
  const today = beijingDay(serverTime);
  const start = new Date(Date.parse(`${today}T00:00:00Z`) - (Number(days) - 1) * day).toISOString().slice(0, 10);
  return dateRange(start, today);
}

export function teacherLeaderboardStudentLink(
  studentId: string,
  form: Pick<TeacherLeaderboardQuery, "subject" | "days">,
  route: { fullPath: string },
  serverTime: string,
): ReturnToTarget {
  const range = leaderboardAnalysisRange(form.days, serverTime);
  return withReturnTo({
    path: `/live/teacher/learning/students/${studentId}`,
    query: {
      ...(form.subject ? { subject: form.subject } : {}),
      ...(range ?? {}),
    },
  }, route);
}
