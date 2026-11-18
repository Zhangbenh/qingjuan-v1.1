import type { TaskSummary } from "../tasks/types";

export interface TeacherDashboard {
  openTasks: number;
  pendingSubmissions: number;
  submittedSubmissions: number;
  gradedSubmissions: number;
  pendingTasks: TaskSummary[];
  recentTasks: TaskSummary[];
  asOf: string;
}

export const WORKBENCH_LIMIT = 5;
