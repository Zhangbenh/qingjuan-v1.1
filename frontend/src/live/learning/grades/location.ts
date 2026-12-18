import type { LocationQuery } from "vue-router";
import { timeToken } from "../../tasks/model";
import { compareInstants } from "../../tasks/timing";
import { isPerformanceView } from "../students/knowledge-performance";
import { beijingDay, dateRange, defaultRange, rangeDays } from "../students/location";
import type { GradeAnalysisLocation, KnowledgeView } from "../cohort/types";

const text = (value: unknown) => typeof value === "string" ? value : "";

export function defaultSchoolYear(serverTime: string) {
  const day = beijingDay(serverTime);
  const year = Number(day.slice(0, 4));
  const month = Number(day.slice(5, 7));
  const start = month >= 9 ? year : year - 1;
  return `${start}-${start + 1}`;
}

function schoolYear(value: unknown, serverTime: string) {
  const year = text(value);
  if (/^\d{4}-\d{4}$/.test(year) && Number(year.slice(5)) === Number(year.slice(0, 4)) + 1) return year;
  return defaultSchoolYear(serverTime);
}

export function gradeAnalysisLocation(query: LocationQuery, serverTime: string): GradeAnalysisLocation {
  const defaults = defaultRange(serverTime);
  const subject = Array.from(text(query.subject).trim()).slice(0, 64).join("");
  const grade = text(query.grade);
  const view: KnowledgeView = isPerformanceView(query.knowledgeView) ? query.knowledgeView : "point";
  return {
    schoolYear: schoolYear(query.schoolYear, serverTime),
    gradeLevel: /^([1-9]|1[0-2])$/.test(grade) ? Number(grade) : 0,
    subject,
    from: query.from === undefined ? defaults.from : text(query.from),
    to: query.to === undefined ? defaults.to : text(query.to),
    commonPapersOnly: query.common === "1",
    knowledgeView: view,
  };
}

export function gradeQuery(location: GradeAnalysisLocation) {
  return {
    schoolYear: location.schoolYear,
    ...(location.gradeLevel ? { grade: String(location.gradeLevel) } : {}),
    ...(location.subject ? { subject: location.subject } : {}),
    from: location.from,
    to: location.to,
    knowledgeView: location.knowledgeView,
    ...(location.commonPapersOnly ? { common: "1" } : {}),
  };
}

export function gradeRequest(location: GradeAnalysisLocation) {
  return {
    schoolYear: location.schoolYear,
    subject: location.subject,
    from: location.from,
    to: location.to,
    commonPapersOnly: location.commonPapersOnly,
  };
}

export function scopeError(value: GradeAnalysisLocation): string {
  if (!/^\d{4}-\d{4}$/.test(value.schoolYear) || Number(value.schoolYear.slice(5)) !== Number(value.schoolYear.slice(0, 4)) + 1) return "学年须为连续的两个年份，例如2026-2027。";
  if (value.gradeLevel < 1 || value.gradeLevel > 12) return "请选择年级。";
  if (!value.subject) return "";
  if (!timeToken(value.from) || !timeToken(value.to) || compareInstants(value.from, value.to)! >= 0) return "请选择有效的任务发布时间范围，结束时间须晚于开始时间。";
  return "";
}

export { dateRange, rangeDays };
