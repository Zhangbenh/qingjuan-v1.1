import type { RouteLocationRaw } from "vue-router";
import type { TaskSummary } from "./types";

type GradingTask = Pick<TaskSummary, "taskId" | "progress">;

/** Summary counters cover the whole task, so this entry also opens all classes. */
export function gradingEntry(task: GradingTask) {
  const available = task.progress.submitted > 0;
  const pending = task.progress.pending > 0;
  return {
    available,
    label: !available ? "暂无可阅答卷" : pending ? `开始阅卷 · ${task.progress.pending}人待阅` : "查看与复核",
    target: {
      path: `/live/teacher/tasks/${task.taskId}/grading`,
      query: { mode: "student", reviewStatus: pending ? "pending" : "all" },
    } satisfies RouteLocationRaw,
  };
}
