import type { LocationQuery } from "vue-router";
import { canonicalAnalysisPath } from "../../grading/analysis-return";
import { readReturnTo } from "../../navigation/return-to";
import { parseGradeChoice } from "../../taught-scope";
import { validId } from "../../papers/model";
import { timeToken } from "../../tasks/model";
import { compareInstants } from "../../tasks/timing";
import { isPerformanceView } from "./knowledge-performance";
import type { StudentAnalysisLocation, StudentFilters } from "./types";

export const studentListPath = "/live/teacher/learning/students";
const integer = (value: unknown, fallback: number, max = 2147483647) => typeof value === "string" && /^[1-9]\d*$/.test(value) && Number.isSafeInteger(Number(value)) && Number(value) <= max ? Number(value) : fallback;
const text = (value: unknown) => typeof value === "string" ? value : "";
export function studentFilters(query: LocationQuery): StudentFilters {
  const subject = Array.from(text(query.subject).trim()).slice(0, 64).join("");
  return {
    keyword: text(query.keyword).slice(0, 100),
    ...(validId(query.classId) ? { classId: query.classId.toLowerCase() } : {}),
    ...(subject ? { subject } : {}),
    ...parseGradeChoice(query),
    page: integer(query.page, 1),
    pageSize: integer(query.pageSize, 20, 100),
  };
}
export function listQuery(filters: StudentFilters) { return Object.fromEntries(Object.entries(filters).filter(([, value]) => value !== undefined && value !== "").map(([key, value]) => [key, String(value)])); }

const day = 86_400_000;
export function beijingDay(value: string): string { return new Date(Date.parse(value) + 8 * 3_600_000).toISOString().slice(0, 10); }
function calendar(value: string): number {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) throw new Error("请选择有效的日期。");
  const parsed = Date.parse(`${value}T00:00:00Z`);
  if (!Number.isFinite(parsed) || new Date(parsed).toISOString().slice(0, 10) !== value) throw new Error("请选择有效的日期。");
  return parsed;
}
export function dateRange(fromDay: string, throughDay: string): { from: string; to: string } {
  const first = calendar(fromDay), last = calendar(throughDay);
  if (last < first) throw new Error("结束日期不能早于开始日期。");
  return { from: new Date(first - 8 * 3_600_000).toISOString(), to: new Date(last + day - 8 * 3_600_000).toISOString() };
}
export function defaultRange(serverTime: string) {
  const today = calendar(beijingDay(serverTime));
  return dateRange(new Date(today - 89 * day).toISOString().slice(0, 10), new Date(today).toISOString().slice(0, 10));
}
export function rangeDays(from: string, to: string) { return { fromDay: timeToken(from) ? beijingDay(from) : "", toDay: timeToken(to) ? beijingDay(new Date(Date.parse(to) - 1).toISOString()) : "" }; }
export function paperTitleParam(value: unknown): string | undefined {
  if (typeof value !== "string") return;
  const title = value.trim();
  if (!title || Array.from(title).length > 200 || /[\u0000-\u001f\u007f]/.test(title)) return;
  return title;
}
/** Widen the default 90 Beijing days so the paper the teacher just opened stays inside the range. */
export function rangeCoveringPublication(publishedAt: string, serverTime: string) {
  const defaults = defaultRange(serverTime);
  if (!timeToken(publishedAt)) return defaults;
  const publishedDay = beijingDay(publishedAt);
  const days = rangeDays(defaults.from, defaults.to);
  if (!days.fromDay || !days.toDay || (publishedDay >= days.fromDay && publishedDay <= days.toDay)) return defaults;
  return dateRange(publishedDay < days.fromDay ? publishedDay : days.fromDay, publishedDay > days.toDay ? publishedDay : days.toDay);
}
export function analysisLocation(query: LocationQuery, serverTime: string): StudentAnalysisLocation {
  const defaults = defaultRange(serverTime);
  const paperReturn = canonicalAnalysisPath(text(query.paperReturn));
  const paperTitle = paperTitleParam(query.paperTitle);
  const returnTo = readReturnTo(query);
  return {
    subject: text(query.subject).trim(),
    from: query.from === undefined ? defaults.from : text(query.from),
    to: query.to === undefined ? defaults.to : text(query.to),
    page: integer(query.page, 1),
    pageSize: integer(query.pageSize, 20, 100),
    knowledgeView: isPerformanceView(query.knowledgeView) ? query.knowledgeView : "unit",
    knowledgePage: integer(query.knowledgePage, 1),
    ...(validId(query.knowledgeNode) ? { knowledgeNode: query.knowledgeNode.toLowerCase() } : {}),
    ...(validId(query.taskId) ? { taskId: query.taskId.toLowerCase() } : {}),
    ...(validId(query.answerId) ? { answerId: query.answerId.toLowerCase() } : {}),
    ...(paperReturn ? { paperReturn } : {}),
    ...(paperTitle ? { paperTitle } : {}),
    ...(returnTo ? { returnTo } : {}),
  };
}
export function scopeError(value: StudentAnalysisLocation): string {
  if (!value.subject || Array.from(value.subject).length > 64) return "请选择分析学科。";
  if (!timeToken(value.from) || !timeToken(value.to) || compareInstants(value.from, value.to)! >= 0) return "请选择有效的任务发布时间范围，结束时间须晚于开始时间。";
  return "";
}
export function analysisQuery(value: StudentAnalysisLocation) { return Object.fromEntries(Object.entries(value).filter(([, item]) => item !== undefined && item !== "").map(([key, item]) => [key, String(item)])); }
export function analysisRequest(value: StudentAnalysisLocation) { const { subject, from, to, page, pageSize } = value; return { subject, from, to, page, pageSize }; }
