import { LiveApiError } from "../../http";
import { validId } from "../../papers/model";
import { timeToken } from "../../tasks/model";
import type { GradeAnalysis, GradeAnalysisLocation } from "../cohort/types";

function invalid(): never { throw new LiveApiError(200, "INVALID_RESPONSE", "年级分析数据不完整或统计不一致，请重新读取核对。"); }
const integer = (value: unknown, minimum = 0): value is number => typeof value === "number" && Number.isSafeInteger(value) && value >= minimum;
const percent = (value: unknown): value is number | null => value === null || (typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= 100);
const delta = (value: unknown): value is number | null => value === null || (typeof value === "number" && Number.isFinite(value) && value >= -100 && value <= 100);
const words = (value: unknown, maximum = 200): value is string => typeof value === "string" && value.length > 0 && Array.from(value).length <= maximum;

function leaksStudents(value: unknown): boolean {
  if (Array.isArray(value)) return value.some(leaksStudents);
  if (!value || typeof value !== "object") return false;
  return Object.entries(value).some(([key, item]) => key === "studentId" || key === "students" || leaksStudents(item));
}

export function assertGradeAnalysis(value: unknown, location: Pick<GradeAnalysisLocation, "schoolYear" | "gradeLevel" | "subject" | "from" | "to" | "commonPapersOnly">): asserts value is GradeAnalysis {
  if (!value || typeof value !== "object" || leaksStudents(value)) invalid();
  const body = value as GradeAnalysis;
  const scope = body.scope;
  if (!scope || scope.schoolYear !== location.schoolYear || scope.gradeLevel !== location.gradeLevel || scope.subject !== location.subject || scope.from !== location.from || scope.to !== location.to || scope.commonPapersOnly !== location.commonPapersOnly) invalid();
  if (!timeToken(body.asOf) || !words(body.coverage?.summary, 8000) || !Array.isArray(body.classes) || !Array.isArray(body.tasks) || !Array.isArray(body.knowledge)) invalid();
  const coverage = body.coverage;
  if (!integer(coverage.taskCount) || body.tasks.length !== coverage.taskCount || !integer(coverage.gradedTaskCount) || !integer(coverage.gradedSubmissionCount) || !integer(coverage.assigned) || !integer(coverage.submitted)) invalid();
  if (coverage.submitted > coverage.assigned || coverage.gradedSubmissionCount > coverage.submitted || !percent(coverage.averageScoreRate) || !percent(coverage.averageSubmissionRate)) invalid();
  if (!Array.isArray(coverage.scoreBands) || coverage.scoreBands.length !== 5 || !Array.isArray(coverage.classes) || coverage.classes.length !== body.classes.length) invalid();
  if (location.commonPapersOnly) {
    if (coverage.commonPaperCount !== coverage.paperCount || !["all-classes-with-data", "at-least-two", "none"].includes(coverage.commonPaperRule ?? "")) invalid();
  } else if (coverage.commonPaperCount !== null || coverage.commonPaperRule !== null) invalid();
  const rated = body.classes.filter(row => row.averageScoreRate !== null);
  if (coverage.averageScoreRate === null && rated.length) invalid();
  for (const row of body.classes) {
    if (!validId(row.classId) || !words(row.className, 80) || typeof row.canViewClassAnalysis !== "boolean" || !percent(row.averageScoreRate) || !percent(row.submissionRate) || !percent(row.highScoreRate) || !delta(row.deltaFromGrade) || !integer(row.attentionCount) || !Array.isArray(row.scoreBands) || row.scoreBands.length !== 5) invalid();
    if (row.averageScoreRate === null && row.deltaFromGrade !== null) invalid();
  }
  for (const node of body.knowledge) {
    if (!validId(node.nodeId) || !words(node.name, 80) || !percent(node.rate) || !node.weakness || !Array.isArray(node.classRates)) invalid();
  }
}
