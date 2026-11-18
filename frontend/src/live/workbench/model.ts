import { LiveApiError } from "../http";
import { assertTaskSummary, timeToken } from "../tasks/model";
import { compareInstants } from "../tasks/timing";
import type { TaskSummary } from "../tasks/types";
import { WORKBENCH_LIMIT, type TeacherDashboard } from "./types";

function invalid(): never { throw new LiveApiError(200, "INVALID_RESPONSE", "工作台响应不完整或统计不一致，请重新读取核对。"); }
const count = (value: unknown): value is number => typeof value === "number" && Number.isSafeInteger(value) && value >= 0;

function assertList(items: TaskSummary[], asOf: string, pending: boolean) {
  if (!Array.isArray(items) || items.length > WORKBENCH_LIMIT || new Set(items.map(item => item?.taskId)).size !== items.length) invalid();
  items.forEach((item, index) => {
    assertTaskSummary(item, asOf);
    if (pending && item.progress.pending <= 0 || compareInstants(item.publishedAt, asOf)! > 0) invalid();
    const previous = items[index - 1];
    if (!previous) return;
    const order = compareInstants(previous.publishedAt, item.publishedAt)!;
    if (pending ? order > 0 : order < 0) invalid();
    if (order === 0 && previous.taskId >= item.taskId) invalid();
  });
}

/** The two lists overlap; counters always come from the server's complete history. */
export function assertDashboard(value: unknown): asserts value is TeacherDashboard {
  try {
    const data = value as TeacherDashboard;
    if (!data || !timeToken(data.asOf) || ![data.openTasks, data.pendingSubmissions, data.submittedSubmissions, data.gradedSubmissions].every(count) || data.pendingSubmissions !== data.submittedSubmissions - data.gradedSubmissions) invalid();
    assertList(data.pendingTasks, data.asOf, true);
    assertList(data.recentTasks, data.asOf, false);
    if ((data.pendingSubmissions === 0) !== (data.pendingTasks.length === 0)) invalid();
    const unique = new Map<string, TaskSummary>();
    for (const task of [...data.pendingTasks, ...data.recentTasks]) {
      const existing = unique.get(task.taskId);
      if (existing && (existing.paperId !== task.paperId || existing.title !== task.title || existing.paperTitle !== task.paperTitle || existing.subject !== task.subject || existing.status !== task.status || existing.availability !== task.availability || existing.publishedAt !== task.publishedAt || existing.closedAt !== task.closedAt || existing.opensAt !== task.opensAt || existing.closesAt !== task.closesAt || existing.timeLimitMinutes !== task.timeLimitMinutes || JSON.stringify(existing.classes) !== JSON.stringify(task.classes) || JSON.stringify(existing.progress) !== JSON.stringify(task.progress))) invalid();
      unique.set(task.taskId, task);
    }
    const visible = [...unique.values()];
    if (visible.filter(task => task.status === "open").length > data.openTasks || visible.reduce((sum, task) => sum + task.progress.pending, 0) > data.pendingSubmissions || visible.reduce((sum, task) => sum + task.progress.submitted, 0) > data.submittedSubmissions || visible.reduce((sum, task) => sum + task.progress.graded, 0) > data.gradedSubmissions) invalid();
  } catch { invalid(); }
}
