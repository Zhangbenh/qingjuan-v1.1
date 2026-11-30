import type { LocationQuery } from "vue-router";
import { validId } from "../papers/model";
import type { AnalysisLocation } from "./types";
const positive = (value: unknown, fallback: number, max = Number.MAX_SAFE_INTEGER) => typeof value === "string" && /^[1-9]\d*$/.test(value) && Number.isSafeInteger(Number(value)) && Number(value) <= max ? Number(value) : fallback;
export function analysisLocation(query: LocationQuery): AnalysisLocation {
  const view = query.view === "matrix" ? "matrix" : "overview";
  return {
    view,
    ...(view === "matrix" && query.matrixDisplay === "table" ? { matrixDisplay: "table" as const } : {}),
    page: positive(query.page, 1, 2147483647),
    pageSize: positive(query.pageSize, 20, 100),
    questionPage: positive(query.questionPage, 1, 50),
    ...(validId(query.classId) ? { classId: query.classId as string } : {}),
    ...(validId(query.answerId) ? { answerId: query.answerId as string } : {}),
  };
}
export function analysisQuery(location: AnalysisLocation): Record<string, string> { return Object.fromEntries(Object.entries(location).filter(([, value]) => value !== undefined).map(([key, value]) => [key, String(value)])); }
export function requestKey(taskId: string, location: AnalysisLocation) { return JSON.stringify([taskId, location.view, location.classId ?? null, ...(location.view === "matrix" ? [location.page, location.pageSize] : [])]); }
