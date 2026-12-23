import type { LocationQuery } from "vue-router";
import { readReturnTo } from "../navigation/return-to";
import { validId } from "../papers/model";
import type { AnalysisLocation } from "./types";
const positive = (value: unknown, fallback: number, max = Number.MAX_SAFE_INTEGER) => typeof value === "string" && /^[1-9]\d*$/.test(value) && Number.isSafeInteger(Number(value)) && Number(value) <= max ? Number(value) : fallback;
export function analysisLocation(query: LocationQuery): AnalysisLocation {
  const view = query.view === "matrix" || query.view === "overview" ? query.view : undefined;
  const detailPage = query.matrixDisplay === "table" && validId(query.answerId) ? positive(query.detailPage, 0, 2147483647) : 0;
  const { scoreSort, detailSort, questionSort } = query;
  const answerSort = detailPage ? detailSort : scoreSort;
  const sortedAnswer = validId(query.answerId) && (answerSort === "score_asc" || answerSort === "score_desc");
  return {
    ...(view ? { view } : {}),
    ...(query.matrixDisplay === "table" ? { matrixDisplay: "table" as const } : {}),
    page: positive(query.page, 1, 2147483647),
    pageSize: positive(query.pageSize, 20, 100),
    questionPage: positive(query.questionPage, 1, 50),
    ...(validId(query.classId) ? { classId: query.classId as string } : {}),
    ...(validId(query.answerId) ? { answerId: query.answerId as string } : {}),
    ...(detailPage ? { detailPage } : {}),
    ...(scoreSort === "score_asc" || scoreSort === "score_desc" ? { scoreSort } : {}),
    ...(detailSort === "score_asc" || detailSort === "score_desc" ? { detailSort } : {}),
    ...(questionSort === "rate_asc" || questionSort === "rate_desc" ? { questionSort } : {}),
    ...(sortedAnswer && validId(query.taskStudentId) && validId(query.paperItemId)
      ? { taskStudentId: query.taskStudentId as string, paperItemId: query.paperItemId as string } : {}),
    ...(readReturnTo(query) ? { returnTo: readReturnTo(query) } : {}),
  };
}
export function analysisQuery(location: AnalysisLocation): Record<string, string> { return Object.fromEntries(Object.entries(location).filter(([, value]) => value !== undefined).map(([key, value]) => [key, String(value)])); }
