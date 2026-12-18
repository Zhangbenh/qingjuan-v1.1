import { LiveApiError } from "../../http";
import { validId } from "../../papers/model";
import { timeToken } from "../../tasks/model";
import type { ClassAnalysis, ClassAnalysisLocation } from "../cohort/types";

function invalid(): never { throw new LiveApiError(200, "INVALID_RESPONSE", "班级分析数据不完整或统计不一致，请重新读取核对。"); }
const integer = (value: unknown, minimum = 0): value is number => typeof value === "number" && Number.isSafeInteger(value) && value >= minimum;
const percent = (value: unknown): value is number | null => value === null || (typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= 100);
const words = (value: unknown, maximum = 200): value is string => typeof value === "string" && value.length > 0 && Array.from(value).length <= maximum;

export function assertClassAnalysis(value: unknown, classId: string, filters: { subject: string; from: string; to: string; pointId?: string }): asserts value is ClassAnalysis {
  if (!value || typeof value !== "object") invalid();
  const body = value as ClassAnalysis;
  if (body.classroom?.classId !== classId || body.scope?.classId !== classId || body.scope.subject !== filters.subject || body.scope.from !== filters.from || body.scope.to !== filters.to) invalid();
  if (!words(body.classroom.name, 80) || !timeToken(body.asOf) || !integer(body.classroom.studentCount) || !["active", "archived"].includes(body.classroom.status)) invalid();
  const coverage = body.coverage;
  if (!coverage || !integer(coverage.taskCount) || !integer(coverage.assigned) || !integer(coverage.submitted) || !integer(coverage.pending) || !integer(coverage.graded) || !percent(coverage.averageScoreRate) || !percent(coverage.averageSubmissionRate)) invalid();
  if (coverage.submitted > coverage.assigned || coverage.graded > coverage.submitted || coverage.pending > coverage.submitted) invalid();
  if (!Array.isArray(body.tasks) || body.tasks.length !== coverage.taskCount) invalid();
  if (body.tasks.reduce((sum, task) => sum + task.gradedCount, 0) !== coverage.graded) invalid();
  if (!Array.isArray(body.students) || !Array.isArray(body.knowledge) || !Array.isArray(coverage.scoreBands) || coverage.scoreBands.length !== 5) invalid();
  const gradedStudents = body.students.filter(student => student.gradedTaskCount > 0);
  if (coverage.averageScoreRate === null && gradedStudents.some(student => student.averageScoreRate !== null)) invalid();
  if (coverage.ungradedStudentCount !== body.students.length - gradedStudents.length) invalid();
  for (const student of body.students) {
    if (!validId(student.studentId) || !words(student.name, 80) || !percent(student.averageScoreRate) || !Array.isArray(student.flags)) invalid();
    if (student.gradedTaskCount === 0 && student.averageScoreRate !== null) invalid();
  }
  for (const node of body.knowledge) {
    if (!validId(node.nodeId) || !words(node.name, 80) || !percent(node.rate) || !integer(node.answerCount) || !integer(node.studentCount)) invalid();
  }
  if (filters.pointId) {
    if (body.knowledgeDetail?.pointId !== filters.pointId) invalid();
  } else if (body.knowledgeDetail !== null) invalid();
}
