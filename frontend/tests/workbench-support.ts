import type { TaskSummary } from "../src/live/tasks/types";
import type { TeacherDashboard } from "../src/live/workbench/types";
import { body, task, time, uuid } from "./task-support";

export const dashboardTime = "2026-11-13T01:00:00.123456Z";
export function dashboardTask(id = 20, pending = 1, graded = 0, publishedAt = time): TaskSummary {
  return { ...task({ ...body(), requestId: uuid(id) }), publishedAt, progress: { expected: 2, submitted: pending + graded, pending, graded, questionCount: 1, pendingAnswers: pending, gradedAnswers: graded } };
}
export function dashboard(overrides: Partial<TeacherDashboard> = {}): TeacherDashboard {
  const first = dashboardTask();
  return { asOf: dashboardTime, openTasks: 1, pendingSubmissions: 1, submittedSubmissions: 1, gradedSubmissions: 0, pendingTasks: [first], recentTasks: [first], ...overrides };
}
