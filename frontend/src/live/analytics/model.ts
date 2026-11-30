import { LiveApiError } from "../http";
import { validId } from "../papers/model";
import { timeToken } from "../tasks/model";
import type { TaskDetail } from "../tasks/types";
import type { AnalysisLocation, ResultCell, StudentResultsFilters, TaskAnalysis, TaskResultsPage } from "./types";
export function invalidAnalysis(): never { throw new LiveApiError(200, "INVALID_RESPONSE", "分析数据不完整或范围不匹配，请重新读取核对。"); }
const integer = (value: unknown, max = Number.MAX_SAFE_INTEGER) => typeof value === "number" && Number.isSafeInteger(value) && value >= 0 && value <= max;
const decimal = (value: unknown, max = Number.MAX_SAFE_INTEGER) => typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= max && Math.abs(value * 100 - Math.round(value * 100)) <= Math.max(.000001, Math.abs(value * 100) * Number.EPSILON * 2);
const nullable = (value: unknown, max?: number) => value === null || decimal(value, max);
const word = (value: unknown, min: number, max: number) => typeof value === "string" && Array.from(value).length >= min && Array.from(value).length <= max;
function only(value: unknown, keys: string[]) { if (!value || typeof value !== "object" || Array.isArray(value) || Object.keys(value).some(key => !keys.includes(key)) || keys.some(key => !(key in value))) invalidAnalysis(); }
function scope(value: { scope: { taskId: string; classId: string | null }; asOf: string }, task: TaskDetail, location: Pick<AnalysisLocation, "classId">) {
  only(value.scope, ["taskId", "classId"]);
  const classes = location.classId ? task.classes.filter(group => group.classId === location.classId) : task.classes;
  if (!classes.length || value.scope.taskId !== task.taskId || value.scope.classId !== (location.classId ?? null) || !timeToken(value.asOf)) invalidAnalysis();
  return classes.reduce((sum, group) => sum + group.expected, 0);
}
export function assertAnalysis(value: unknown, task: TaskDetail, location: AnalysisLocation): asserts value is TaskAnalysis {
  try {
    only(value, ["scope", "asOf", "stats", "questions", "distribution"]); const a = value as TaskAnalysis, expected = scope(a, task, location), s = a.stats;
    only(s, ["expected", "submitted", "pending", "graded", "average", "max", "min", "fullScore"]);
    if (s.expected !== expected || s.fullScore !== task.paper.fullScore || !integer(s.submitted, expected) || !integer(s.graded, s.submitted) || s.pending !== s.submitted - s.graded || ![s.average, s.max, s.min].every(n => nullable(n, s.fullScore)) || (s.graded === 0 ? [s.average, s.max, s.min].some(n => n !== null) : [s.average, s.max, s.min].some(n => n === null) || s.min! > s.average! || s.average! > s.max!)) invalidAnalysis();
    if (!Array.isArray(a.questions) || a.questions.length !== task.questions.length || !Array.isArray(a.distribution) || a.distribution.length !== 5) invalidAnalysis();
    a.questions.forEach((q, index) => {
      only(q, ["paperItemId", "order", "questionType", "stem", "fullScore", "gradedCount", "average", "rate", "correctRate", "unanswered", "optionCounts"]); const item = task.questions[index]!;
      if (q.paperItemId !== item.paperItemId || q.order !== item.order || q.questionType !== item.questionType || q.fullScore !== item.score || !integer(q.gradedCount, s.submitted) || !integer(q.unanswered, s.submitted) || !nullable(q.average, q.fullScore) || !nullable(q.rate, 100) || !nullable(q.correctRate, 100) || (q.gradedCount === 0 ? q.average !== null || q.rate !== null || q.correctRate !== null : q.average === null || q.rate === null || (["single", "multiple", "judge"].includes(q.questionType) ? q.correctRate === null : q.correctRate !== null))) invalidAnalysis();
      if (!Array.isArray(q.stem) || !q.stem.length || q.stem.some(block => !block || (block.type === "text" ? !word(block.text, 0, 50000) : block.type !== "image" || !validId(block.mediaId) || block.alt !== undefined && !word(block.alt, 0, 300)))) invalidAnalysis();
      if (!q.optionCounts || typeof q.optionCounts !== "object" || Array.isArray(q.optionCounts) || Object.entries(q.optionCounts).some(([key, count]) => !word(key, 1, 32) || !integer(count, s.submitted)) || !["single", "multiple", "judge"].includes(q.questionType) && Object.keys(q.optionCounts).length > 0) invalidAnalysis();
    });
    a.distribution.forEach((band, index) => { only(band, ["label", "lowerRate", "upperRate", "upperInclusive", "count"]); if (!word(band.label, 1, 120) || band.lowerRate !== index * 20 || band.upperRate !== (index + 1) * 20 || band.upperInclusive !== (index === 4) || !integer(band.count, s.graded)) invalidAnalysis(); });
    if (a.distribution.reduce((sum, band) => sum + band.count, 0) !== s.graded) invalidAnalysis();
  } catch { invalidAnalysis(); }
}
export function assertResults(value: unknown, task: TaskDetail, location: StudentResultsFilters): asserts value is TaskResultsPage {
  try {
    only(value, ["scope", "asOf", "questions", "items", "page", "pageSize", "total"]); const a = value as TaskResultsPage, expected = scope(a, task, location);
    if (a.page !== location.page || a.pageSize !== location.pageSize || a.total !== expected || !Array.isArray(a.questions) || a.questions.length !== task.questions.length || !Array.isArray(a.items) || a.items.length !== Math.max(0, Math.min(location.pageSize, expected - (location.page - 1) * location.pageSize)) || new Set(a.items.map(row => row.taskStudentId)).size !== a.items.length) invalidAnalysis();
    a.questions.forEach((q, index) => { only(q, ["paperItemId", "order", "questionType", "fullScore"]); const item = task.questions[index]!; if (q.paperItemId !== item.paperItemId || q.order !== item.order || q.questionType !== item.questionType || q.fullScore !== item.score) invalidAnalysis(); });
    const answerIds = new Set<string>();
    a.items.forEach(row => {
      only(row, ["taskStudentId", "student", "answerStatus", "gradingStatus", "totalScore", "cells"]); const student = row.student;
      only(student, ["studentId", "name", "number", "classId", "className", "schoolYear", "gradeLevel"]); const group = task.classes.find(c => c.classId === student.classId);
      if (!validId(row.taskStudentId) || !validId(student.studentId) || !word(student.name, 1, 80) || !word(student.number, 1, 32) || !group || location.classId && student.classId !== location.classId || group.name !== student.className || group.schoolYear !== student.schoolYear || group.gradeLevel !== student.gradeLevel || !["not_started", "draft", "submitted"].includes(row.answerStatus) || !["not_submitted", "pending", "graded"].includes(row.gradingStatus) || !nullable(row.totalScore, task.paper.fullScore) || !Array.isArray(row.cells) || row.cells.length !== a.questions.length) invalidAnalysis();
      row.cells.forEach((cell, index) => {
        only(cell, ["paperItemId", "answerId", "answerState", "gradingState", "score"]); const header = a.questions[index]!;
        if (cell.paperItemId !== header.paperItemId || !["not_submitted", "unanswered", "answered"].includes(cell.answerState) || !["not_applicable", "pending", "graded"].includes(cell.gradingState)) invalidAnalysis();
        if (row.answerStatus !== "submitted") { if (cell.answerState !== "not_submitted" || cell.answerId !== null || cell.gradingState !== "not_applicable" || cell.score !== null) invalidAnalysis(); }
        else { if (!validId(cell.answerId) || answerIds.has(cell.answerId!) || cell.answerState === "not_submitted" || (cell.gradingState === "graded" ? !decimal(cell.score, header.fullScore) : cell.gradingState !== "pending" || cell.score !== null)) invalidAnalysis(); answerIds.add(cell.answerId!); }
      });
      const allGraded = row.cells.every(cell => cell.gradingState === "graded");
      if (row.answerStatus !== "submitted" ? row.gradingStatus !== "not_submitted" || row.totalScore !== null : allGraded ? row.gradingStatus !== "graded" || row.totalScore === null || Math.round(row.totalScore * 100) !== row.cells.reduce((sum, cell) => sum + Math.round(cell.score! * 100), 0) : row.gradingStatus !== "pending" || row.totalScore !== null) invalidAnalysis();
    });

  } catch { invalidAnalysis(); }
}
const hundredScore = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 });

export function formatHundredScore(score: number | null, fullScore: number): string | null {
  if (score === null || fullScore <= 0) return null;
  const converted = (score / fullScore) * 100;
  if (converted > 0 && converted < 0.01) return "<0.01分";
  if (converted > 99.99 && converted < 100) return ">99.99分";
  return `${hundredScore.format(converted)}分`;
}

export function cellLabel(cell: ResultCell, scoreText = `${cell.score}分`): string {
  if (cell.answerState === "not_submitted") return "尚未提交";
  return `${cell.answerState === "unanswered" ? "未作答·" : ""}${cell.gradingState === "pending" ? "待阅" : scoreText}`;
}
export function stemSummary(stem: QuestionAnalysisStem): string { return stem.filter(block => block.type === "text").map(block => block.text).join(" ").slice(0, 100) || "图片题干"; }
type QuestionAnalysisStem = TaskAnalysis["questions"][number]["stem"];
