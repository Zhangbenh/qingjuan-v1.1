import type { LocationQuery } from "vue-router";
import { LiveApiError } from "../http";
import { validId } from "../papers/model";
import type { CollectionFilters, CollectionPage, PendingPublish, PublishBody, PublishResult, TaskDetail, TaskFilters, TaskPage, TaskProgress, TaskSummary, CloseResult } from "./types";
import { availabilityAt, compareInstants, MAX_TIME_LIMIT, sameInstant } from "./timing";
export const taskLabels = { active: "开放中", open: "未结束（含待开始/已截止）", closed: "已结束", all: "全部状态" };
export const answerLabels = { not_started: "未开始", draft: "答题中", submitted: "已提交" };
export const gradingLabels = { not_submitted: "未提交", pending: "待阅", graded: "已阅" };
const text = (value: unknown) => typeof value === "string" ? value : "";
const positive = (value: unknown, fallback: number, max = Number.MAX_SAFE_INTEGER) => typeof value === "string" && /^[1-9][0-9]*$/.test(value) && Number.isSafeInteger(Number(value)) && Number(value) <= max ? Number(value) : fallback;
export const timeToken = (value: unknown): value is string => typeof value === "string" && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z$/.test(value) && Number.isFinite(Date.parse(value));
const year = (value: unknown) => typeof value === "string" && /^[0-9]{4}-[0-9]{4}$/.test(value) && Number(value.slice(5)) === Number(value.slice(0, 4)) + 1;
const words = (value: unknown, min: number, max: number) => typeof value === "string" && Array.from(value).length >= min && Array.from(value).length <= max;
const integer = (value: unknown, min = 0, max = Number.MAX_SAFE_INTEGER) => typeof value === "number" && Number.isSafeInteger(value) && value >= min && value <= max;
const score = (value: unknown, positive = false) => typeof value === "number" && Number.isFinite(value) && value >= (positive ? .01 : 0) && (!positive || value <= 999999.99) && Math.abs(value * 100 - Math.round(value * 100)) <= Math.max(.000001, Math.abs(value * 100) * Number.EPSILON * 2);
export function invalidTask(): never { throw new LiveApiError(200, "INVALID_RESPONSE", "任务响应不完整或对象不匹配，请停止操作并重新读取核对。"); }
function assertProgress(p: TaskProgress) {
  if (!p || ![p.expected, p.submitted, p.pending, p.graded, p.pendingAnswers, p.gradedAnswers].every((v) => integer(v)) || !integer(p.questionCount, 1, 999) || p.submitted > p.expected || p.graded > p.submitted || p.pending !== p.submitted - p.graded || p.gradedAnswers + p.pendingAnswers > p.submitted * p.questionCount || p.gradedAnswers < p.graded * p.questionCount) invalidTask();
}
function assertTiming(t: { opensAt: string | null; closesAt: string | null; timeLimitMinutes: number | null }) {
  if ((t.opensAt !== null && !timeToken(t.opensAt)) || (t.closesAt !== null && !timeToken(t.closesAt)) || (t.opensAt !== null && t.closesAt !== null && compareInstants(t.closesAt, t.opensAt)! <= 0) || (t.timeLimitMinutes !== null && !integer(t.timeLimitMinutes, 1, MAX_TIME_LIMIT))) invalidTask();
}
export function assertTaskSummary(value: unknown, serverNow?: string): asserts value is TaskSummary {
  try {
    const t = value as TaskSummary;
    if (!t || !validId(t.taskId) || !validId(t.paperId) || !words(t.title, 1, 200) || !words(t.paperTitle, 1, 200) || !words(t.subject, 1, 64) || !["open", "closed"].includes(t.status) || !timeToken(t.publishedAt) || (t.status === "open" ? t.closedAt !== null : !timeToken(t.closedAt)) || !Array.isArray(t.classes) || !t.classes.length || t.classes.length > 100 || new Set(t.classes.map((c) => c.classId)).size !== t.classes.length) invalidTask();
    assertTiming(t);
    if (!["scheduled", "active", "expired", "closed"].includes(t.availability) || (t.status === "closed" ? t.availability !== "closed" : t.availability === "closed") || serverNow && t.availability !== availabilityAt(t, serverNow)) invalidTask();
    t.classes.forEach((c) => { if (!validId(c.classId) || !words(c.name, 1, 80) || !year(c.schoolYear) || !integer(c.gradeLevel, 1, 12) || !integer(c.expected, 1)) invalidTask(); });
    if (new Set(t.classes.map((c) => c.schoolYear)).size !== 1) invalidTask();
    assertProgress(t.progress); if (t.classes.reduce((n, c) => n + c.expected, 0) !== t.progress.expected) invalidTask();
  } catch { invalidTask(); }
}
export function assertTaskDetail(value: unknown, expectedId?: string, ownerId?: string): asserts value is TaskDetail {
  if (!timeToken((value as TaskDetail)?.serverNow)) invalidTask();
  assertTaskSummary(value, (value as TaskDetail).serverNow);
  try {
    const t = value as TaskDetail;
    if (expectedId && t.taskId !== expectedId || ownerId && t.publishedBy !== ownerId || !validId(t.publishedBy) || !words(t.instructions, 0, 10000) || !t.paper || t.paper.id !== t.paperId || t.paper.title !== t.paperTitle || t.paper.subject !== t.subject || !["locked", "archived"].includes(t.paper.status) || !timeToken(t.paper.updatedAt) || !timeToken(t.paper.createdAt) || !words(t.paper.description, 0, 10000) || !score(t.paper.fullScore) || !Array.isArray(t.paper.allowedActions) || !Array.isArray(t.questions) || t.questions.length !== t.progress.questionCount || t.paper.questionCount !== t.questions.length || new Set(t.questions.map((q) => q.paperItemId)).size !== t.questions.length) invalidTask();
    t.questions.forEach((q, index) => { if (!validId(q.paperItemId) || q.order !== index + 1 || !["single", "multiple", "judge", "blank", "essay"].includes(q.questionType) || !score(q.score, true)) invalidTask(); });
    if (Math.round(t.paper.fullScore * 100) !== t.questions.reduce((n, q) => n + Math.round(q.score * 100), 0)) invalidTask();
  } catch { invalidTask(); }
}
function normalizeInstant(value: string | null | undefined): string | null {
  if (value == null) return null;
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)$/.test(value)) invalidTask();
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) invalidTask();
  const fraction = /\.(\d{1,6})(?:Z|[+-]\d\d:\d\d)$/.exec(value)?.[1] ?? "";
  return date.toISOString().replace(/\.\d{3}Z$/, `.${fraction.padEnd(6, "0")}Z`);
}
export function normalizePublish(body: PublishBody): PublishBody {
  const normalized: PublishBody = { opensAt: normalizeInstant(body.opensAt), closesAt: normalizeInstant(body.closesAt), timeLimitMinutes: body.timeLimitMinutes ?? null, requestId: body.requestId.toLowerCase(), paperId: body.paperId.toLowerCase(), expectedPaperUpdatedAt: body.expectedPaperUpdatedAt, classIds: [...new Set(body.classIds.map((id) => id.toLowerCase()))].sort(), title: body.title.trim(), instructions: body.instructions };
  if (body.studentIds != null) normalized.studentIds = [...new Set(body.studentIds.map((id) => id.toLowerCase()))].sort();
  if (body.studentClasses != null) {
    const seen = new Map<string, string>();
    for (const item of body.studentClasses) {
      const studentId = item.studentId.toLowerCase();
      const classId = item.classId.toLowerCase();
      if (seen.has(studentId) && seen.get(studentId) !== classId) invalidTask();
      seen.set(studentId, classId);
    }
    normalized.studentClasses = [...seen.entries()].sort((left, right) => left[0].localeCompare(right[0])).map(([studentId, classId]) => ({ studentId, classId }));
    if (normalized.studentIds && (normalized.studentClasses.length !== normalized.studentIds.length || normalized.studentClasses.some((item) => !normalized.studentIds!.includes(item.studentId)))) invalidTask();
  }
  return normalized;
}
export function assertPublishResult(value: unknown, body: PublishBody, ownerId: string): asserts value is PublishResult {
  const result = value as PublishResult; assertTaskDetail(result?.task, body.requestId, ownerId);
  if (!sameInstant(result.task.opensAt, body.opensAt ?? null) || !sameInstant(result.task.closesAt, body.closesAt ?? null) || result.task.timeLimitMinutes !== (body.timeLimitMinutes ?? null) || typeof result.replayed !== "boolean" || result.task.paperId !== body.paperId || result.task.title !== body.title.trim() || result.task.instructions !== body.instructions || JSON.stringify(result.task.classes.map((c) => c.classId).sort()) !== JSON.stringify([...new Set(body.classIds)].sort())) invalidTask();
  if (body.studentIds != null) {
    const count = new Set(body.studentIds.map((id) => id.toLowerCase())).size;
    if (!count || result.task.progress.expected !== count) invalidTask();
  }
  if (body.studentClasses?.length) {
    const counts = new Map<string, number>();
    body.studentClasses.forEach((item) => { const classId = item.classId.toLowerCase(); counts.set(classId, (counts.get(classId) ?? 0) + 1); });
    if (result.task.classes.some((item) => item.expected !== (counts.get(item.classId) ?? 0))) invalidTask();
  }
}
export function assertTaskPage(value: unknown, filters: TaskFilters): asserts value is TaskPage {
  const p = value as TaskPage;
  if (!p || !timeToken(p.serverNow) || !Array.isArray(p.items) || !integer(p.total) || p.page !== filters.page || p.pageSize !== filters.pageSize || p.items.length > p.pageSize || new Set(p.items.map((t) => t.taskId)).size !== p.items.length) invalidTask();
  p.items.forEach(item => assertTaskSummary(item, p.serverNow));
}
export function assertCollection(value: unknown, task: TaskDetail, filters: CollectionFilters): asserts value is CollectionPage {
  try {
    const page = value as CollectionPage;
    if (!page || page.scope?.taskId !== task.taskId || page.scope.classId !== (filters.classId ?? null) || !Array.isArray(page.items) || !integer(page.total) || page.page !== filters.page || page.pageSize !== filters.pageSize || page.items.length > page.pageSize || new Set(page.items.map((r) => r.taskStudentId)).size !== page.items.length) invalidTask();
    assertProgress(page.progress);
    const classes = filters.classId ? task.classes.filter((c) => c.classId === filters.classId) : task.classes;
    if (!classes.length || page.progress.expected !== classes.reduce((n, c) => n + c.expected, 0) || page.progress.questionCount !== task.progress.questionCount) invalidTask();
    page.items.forEach((r) => {
      const c = classes.find((c) => c.classId === r.student.classId);
      if (!validId(r.taskStudentId) || !validId(r.student.studentId) || !c || r.student.className !== c.name || r.student.schoolYear !== c.schoolYear || r.student.gradeLevel !== c.gradeLevel || !words(r.student.name, 1, 80) || !words(r.student.number, 1, 32) || !["not_started", "draft", "submitted"].includes(r.answerStatus) || !["not_submitted", "pending", "graded"].includes(r.gradingStatus) || ![r.startedAt, r.savedAt, r.submittedAt].every((v) => v === null || timeToken(v)) || !integer(r.gradedCount, 0, page.progress.questionCount) || r.questionCount !== page.progress.questionCount) invalidTask();
      if (r.answerStatus !== "submitted" ? r.gradingStatus !== "not_submitted" || r.totalScore !== null || r.gradedCount !== 0 || r.submittedAt !== null : r.submittedAt === null || (r.gradingStatus === "graded" ? r.gradedCount !== r.questionCount || (!score(r.totalScore) || r.totalScore! > task.paper.fullScore) : r.gradingStatus !== "pending" || r.totalScore !== null || r.gradedCount >= r.questionCount)) invalidTask();
    });
  } catch { invalidTask(); }
}
export function assertClosed(value: unknown, id: string): asserts value is CloseResult { const v = value as CloseResult; if (!v || v.taskId !== id || v.status !== "closed" || !timeToken(v.closedAt)) invalidTask(); }
export function taskFilters(query: LocationQuery): TaskFilters {
  const gradeLevel = positive(query.gradeLevel, 0, 12);
  const gradeScope = query.gradeScope === "teaching" || query.gradeScope === "all" ? query.gradeScope : undefined;
  const status = query.status === "open" || query.status === "closed" || query.status === "active" || query.status === "all" ? query.status : undefined;
  return { page: positive(query.page, 1), pageSize: positive(query.pageSize, 20, 100), keyword: text(query.keyword).slice(0, 100), owner: query.owner === "mine" ? "mine" : "all", ...(status ? { status } : {}), ...(text(query.subject).trim() ? { subject: text(query.subject).trim().slice(0, 64) } : {}), ...(year(query.schoolYear) ? { schoolYear: text(query.schoolYear) } : {}), ...(gradeLevel ? { gradeLevel } : gradeScope ? { gradeScope } : {}), ...(validId(query.classId) ? { classId: query.classId } : {}), ...(timeToken(query.from) ? { from: query.from } : {}), ...(timeToken(query.to) ? { to: query.to } : {}) };
}
export function collectionFilters(query: LocationQuery): CollectionFilters {
  return { page: positive(query.page, 1), pageSize: positive(query.pageSize, 20, 100), keyword: text(query.keyword).slice(0, 100), ...(validId(query.classId) ? { classId: query.classId } : {}), ...(Object.keys(answerLabels).includes(text(query.answerStatus)) ? { answerStatus: query.answerStatus as CollectionFilters["answerStatus"] } : {}), ...(Object.keys(gradingLabels).includes(text(query.gradingStatus)) ? { gradingStatus: query.gradingStatus as CollectionFilters["gradingStatus"] } : {}) };
}
export function toQuery(filters: object) { return Object.fromEntries(Object.entries(filters).filter(([, value]) => value !== undefined && value !== "").map(([key, value]) => [key, String(value)])); }
export function assertPending(value: unknown, ownerId: string): asserts value is PendingPublish {
  const record = value as PendingPublish, b = record?.body;
  if (!record || record.version !== 2 || record.ownerId !== ownerId || !["pending", "confirmed"].includes(record.phase) || !b || !validId(b.requestId) || !validId(b.paperId) || !timeToken(b.expectedPaperUpdatedAt) || !Array.isArray(b.classIds) || !b.classIds.length || b.classIds.length > 100 || !b.classIds.every(validId) || !words(b.title, 1, 200) || !words(b.instructions, 0, 10000) || record.phase === "confirmed" && record.taskId !== b.requestId) invalidTask();
  if (b.studentIds != null && (!Array.isArray(b.studentIds) || !b.studentIds.length || b.studentIds.length > 500 || new Set(b.studentIds).size !== b.studentIds.length || !b.studentIds.every(validId))) invalidTask();
  if (b.studentClasses != null) {
    const ids = Array.isArray(b.studentClasses) ? b.studentClasses.map((item) => item?.studentId) : [];
    if (!b.studentIds || ids.length !== b.studentIds.length || new Set(ids).size !== ids.length || ids.some((id) => !b.studentIds!.includes(id)) || !b.studentClasses.every((item) => validId(item?.studentId) && validId(item?.classId) && b.classIds.includes(item.classId))) invalidTask();
  }
  assertTiming(b);
}
