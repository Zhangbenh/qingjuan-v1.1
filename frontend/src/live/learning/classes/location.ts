import type { LocationQuery } from "vue-router";
import { readReturnTo } from "../../navigation/return-to";
import { validId } from "../../papers/model";
import { timeToken } from "../../tasks/model";
import { compareInstants } from "../../tasks/timing";
import { isPerformanceView } from "../students/knowledge-performance";
import { dateRange, defaultRange, rangeDays } from "../students/location";
import type { ClassAnalysisLocation, KnowledgeView } from "../cohort/types";

const text = (value: unknown) => typeof value === "string" ? value : "";

export function classAnalysisLocation(classId: unknown, query: LocationQuery, serverTime: string): ClassAnalysisLocation {
  const defaults = defaultRange(serverTime);
  const subject = Array.from(text(query.subject).trim()).slice(0, 64).join("");
  const view: KnowledgeView = isPerformanceView(query.knowledgeView) ? query.knowledgeView : "point";
  return {
    classId: validId(classId) ? String(classId).toLowerCase() : "",
    subject,
    from: query.from === undefined ? defaults.from : text(query.from),
    to: query.to === undefined ? defaults.to : text(query.to),
    knowledgeView: view,
    includeArchived: query.archived === "1",
    ...(validId(query.pointId) ? { pointId: String(query.pointId).toLowerCase() } : {}),
    ...(readReturnTo(query) ? { returnTo: readReturnTo(query) } : {}),
  };
}

export function classQuery(location: ClassAnalysisLocation) {
  return {
    ...(location.subject ? { subject: location.subject } : {}),
    from: location.from,
    to: location.to,
    knowledgeView: location.knowledgeView,
    ...(location.includeArchived ? { archived: "1" } : {}),
    ...(location.pointId ? { pointId: location.pointId } : {}),
    ...(location.returnTo ? { returnTo: location.returnTo } : {}),
  };
}

export function classRequest(location: ClassAnalysisLocation) {
  return {
    subject: location.subject,
    from: location.from,
    to: location.to,
    ...(location.pointId ? { pointId: location.pointId } : {}),
  };
}

export function scopeError(value: ClassAnalysisLocation): string {
  if (!value.classId) return "";
  if (!value.subject) return "";
  if (!timeToken(value.from) || !timeToken(value.to) || compareInstants(value.from, value.to)! >= 0) return "请选择有效的任务发布时间范围，结束时间须晚于开始时间。";
  return "";
}

export { dateRange, rangeDays };
