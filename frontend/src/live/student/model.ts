import { LiveApiError } from "../http";
import { validId } from "../papers/model";
import { timeToken } from "../tasks/model";
import { availabilityAt, compareInstants, MAX_TIME_LIMIT } from "../tasks/timing";
import type { AnswerValue, Receipt, ReceiptResult, ReceiptReview, SavedAnswer, StudentAnswer, StudentFilters, StudentPage, StudentQuestion, StudentView, SubmissionStatus } from "./types";
export const clone = <T>(value: T): T => JSON.parse(JSON.stringify(value));
export const equal = (a: unknown,b: unknown) => JSON.stringify(a) === JSON.stringify(b);
const integer = (v: unknown,min=0,max=Number.MAX_SAFE_INTEGER) => typeof v === "number" && Number.isSafeInteger(v) && v >= min && v <= max;
const text = (v: unknown,min=0,max=10000) => typeof v === "string" && Array.from(v).length >= min && Array.from(v).length <= max;
const nullableTime = (v: unknown) => v === null || timeToken(v);
export function invalidStudent(): never { throw new LiveApiError(200,"INVALID_RESPONSE","学生数据不完整或对象不匹配，已停止操作，请重新核对。"); }
function only(value: unknown,keys:string[]) { if (!value || typeof value!=="object" || Array.isArray(value) || Object.keys(value).some(key=>!keys.includes(key))) invalidStudent(); }
const baseKeys=["taskId","taskStudentId","title","taskStatus","answerStatus","canStart","canSave","canSubmit","readOnly","serverNow","availability","effectiveDeadlineAt","autoSubmitPending"];
function privateFields(value: unknown) { if (Array.isArray(value)) return value.forEach(privateFields); if (!value || typeof value !== "object") return; for (const [key,child] of Object.entries(value)) { if (["referenceAnswer","rubric","gradingDraft","gradedBy","totalScore","knowledgeTags","knowledgeGroups","knowledgePointIds","loginName"].includes(key)) invalidStudent(); privateFields(child); } }
export function blankAnswer(q: StudentQuestion): AnswerValue { return q.questionType === "multiple" ? [] : q.questionType === "blank" ? Array.from({length:q.blankCount},()=>"") : ""; }
export function complete(q: StudentQuestion,value: AnswerValue): boolean { return q.questionType === "blank" ? Array.isArray(value) && value.length === q.blankCount && value.every(v=>v.trim()) : Array.isArray(value) ? value.length > 0 : value.trim().length > 0; }
function assertQuestion(q: StudentQuestion,order: number) {
  only(q,["paperItemId","order","questionType","stem","options","blankCount","score"]);
  if (!q || !validId(q.paperItemId) || q.order !== order || !["single","multiple","judge","blank","essay"].includes(q.questionType) || !integer(q.blankCount,0,999) || typeof q.score !== "number" || !Number.isFinite(q.score) || q.score <= 0 || !Array.isArray(q.stem) || !q.stem.length || !Array.isArray(q.options) || q.options.length > 20 || new Set(q.options.map(o=>o.id)).size !== q.options.length) invalidStudent();
  const blocks = [...q.stem,...q.options.flatMap(o=>{ only(o,["id","content"]); if (!text(o.id,1,32) || !Array.isArray(o.content) || !o.content.length) invalidStudent(); return o.content; })];
  blocks.forEach(b=>{ only(b,b?.type==="text"?["type","text"]:["type","mediaId","alt"]); if (!b || (b.type === "text" ? typeof b.text !== "string" : b.type !== "image" || !validId(b.mediaId) || b.alt !== undefined && typeof b.alt !== "string")) invalidStudent(); });
  if ((q.questionType === "single" || q.questionType === "multiple") ? q.options.length < 2 : q.options.length !== 0) invalidStudent();
  if (q.questionType === "blank" ? q.blankCount < 1 : q.blankCount !== 0) invalidStudent();
}
export function assertAnswer(a: StudentAnswer,q: StudentQuestion) {
  if (!a || a.paperItemId !== q.paperItemId || !integer(a.version) || (a.answerId === null ? a.version !== 0 : !validId(a.answerId) || a.version < 1)) invalidStudent();
  assertAnswerValue(a.answerContent, q);
}
function assertAnswerValue(v: unknown, q: StudentQuestion) {
  if (q.questionType === "multiple" || q.questionType === "blank") { if (!Array.isArray(v) || !v.every(x=>typeof x === "string")) invalidStudent(); if (q.questionType === "blank" ? v.length !== q.blankCount : new Set(v).size !== v.length || v.some(x=>!q.options.some(o=>o.id === x))) invalidStudent(); }
  else if (typeof v !== "string" || q.questionType === "single" && v !== "" && !q.options.some(o=>o.id === v) || q.questionType === "judge" && !["","true","false"].includes(v)) invalidStudent();
}
function assertTiming(t: {opensAt:string|null;closesAt:string|null;timeLimitMinutes:number|null;taskStatus:"open"|"closed";availability:string},now:string) { if (!nullableTime(t.opensAt) || !nullableTime(t.closesAt) || t.timeLimitMinutes !== null && !integer(t.timeLimitMinutes,1,MAX_TIME_LIMIT) || t.opensAt && t.closesAt && compareInstants(t.closesAt,t.opensAt)! <= 0 || t.availability !== availabilityAt({...t,status:t.taskStatus},now)) invalidStudent(); }
export function assertReceipt(v: unknown,taskId:string,taskStudentId?:string): asserts v is Receipt { privateFields(v); only(v,["taskId","taskStudentId","title","status","submittedAt","submissionSource"]); const r=v as Receipt; if (!r || r.taskId !== taskId || !validId(r.taskStudentId) || taskStudentId && r.taskStudentId !== taskStudentId || !text(r.title,1,200) || r.status !== "submitted" || !timeToken(r.submittedAt) || !["student","timeout","teacher_close",null].includes(r.submissionSource)) invalidStudent(); }

export function assertSubmissionStatus(value: unknown, taskId: string, taskStudentId: string): asserts value is SubmissionStatus {
  only(value, ["receipt"]);
  const { receipt } = value as SubmissionStatus;
  if (receipt !== null) assertReceipt(receipt, taskId, taskStudentId);
}

export function assertReceiptResult(value: unknown, taskId: string): asserts value is ReceiptResult {
  only(value, ["receipt", "result"]);
  const { receipt, result } = value as ReceiptResult;
  assertReceipt(receipt, taskId);
  if (result?.status === "grading") {
    only(result, ["status"]);
    return;
  }
  only(result, ["status", "totalScore", "fullScore"]);
  if (result?.status !== "graded" || !Number.isFinite(result.fullScore) || result.fullScore <= 0
    || !Number.isFinite(result.totalScore) || result.totalScore < 0 || result.totalScore > result.fullScore) invalidStudent();
}
export function assertReceiptReview(value: unknown, taskId: string): asserts value is ReceiptReview {
  only(value, ["receipt", "result", "review"]);
  const { receipt, result, review } = value as ReceiptReview;
  assertReceiptResult({ receipt, result }, taskId);
  if (result.status === "grading") {
    if (review !== null) invalidStudent();
    return;
  }
  if (!Array.isArray(review) || review.length > 999) invalidStudent();
  let lastOrder = 0;
  const seen = new Set<string>();
  for (const item of review) {
    only(item, ["question", "answerContent", "referenceAnswer", "explanation", "score", "knowledgePoints"]);
    const { question, score, knowledgePoints } = item;
    if (!question || !integer(question.order, lastOrder + 1, 999)) invalidStudent();
    assertQuestion(question, question.order);
    if (seen.has(question.paperItemId) || !Number.isFinite(score) || score < 0 || score >= question.score) invalidStudent();
    assertAnswerValue(item.answerContent, question);
    assertAnswerValue(item.referenceAnswer, question);
    if (!text(item.explanation)) invalidStudent();
    if (!Array.isArray(knowledgePoints) || knowledgePoints.length > 20) invalidStudent();
    const points = new Set<string>();
    for (const point of knowledgePoints) {
      only(point, ["id", "name", "lessonName", "path"]);
      if (!validId(point.id) || points.has(point.id) || !text(point.name, 1, 50)
        || !text(point.lessonName, 1, 50)) invalidStudent();
      if (point.path !== undefined) {
        const path = point.path;
        only(path, ["unitId", "unitName", "unitOrder", "lessonId", "lessonOrder", "pointOrder"]);
        if (!validId(path.unitId) || !validId(path.lessonId) || !text(path.unitName, 1, 50)
          || !integer(path.unitOrder, 1) || !integer(path.lessonOrder, 1) || !integer(path.pointOrder, 1)) invalidStudent();
      }
      points.add(point.id);
    }
    seen.add(question.paperItemId);
    lastOrder = question.order;
  }
}
export function assertView(value: unknown,id:string): asserts value is StudentView {
  privateFields(value); const v=value as StudentView;
  if (!v || v.taskId !== id || !validId(v.taskStudentId) || !text(v.title,1,200) || !["open","closed"].includes(v.taskStatus) || !timeToken(v.serverNow) || !["scheduled","active","expired","closed"].includes(v.availability) || [v.readOnly,v.canStart,v.canSave,v.canSubmit].some(x=>typeof x !== "boolean")) invalidStudent();
  if (v.taskStatus === "closed" ? v.availability !== "closed" : v.availability === "closed") invalidStudent();
  if (!nullableTime(v.effectiveDeadlineAt) || typeof v.autoSubmitPending !== "boolean") invalidStudent();
  if (v.answerStatus === "submitted") { only(v,[...baseKeys,"receipt"]); if (!v.readOnly || v.canStart || v.canSave || v.canSubmit || v.autoSubmitPending || "questions" in v || "answers" in v) invalidStudent(); assertReceipt(v.receipt,id,v.taskStudentId); return; }
  if (!["not_started","draft"].includes(v.answerStatus) || !text(v.paperTitle,1,200) || !text(v.subject,1,64) || !text(v.instructions) || !timeToken(v.publishedAt) || !integer(v.questionCount,1,999) || typeof v.fullScore !== "number" || !Number.isFinite(v.fullScore) || v.fullScore <= 0 || !Array.isArray(v.questions) || !Array.isArray(v.answers)) invalidStudent();
  only(v,[...baseKeys,"paperTitle","subject","instructions","publishedAt","questionCount","fullScore","opensAt","closesAt","timeLimitMinutes","startedAt","savedAt","questions","answers"]);
  v.answers.forEach(a=>only(a,["paperItemId","answerId","answerContent","version"]));
  assertTiming(v,v.serverNow); if (v.effectiveDeadlineAt !== undefined && !nullableTime(v.effectiveDeadlineAt) || v.autoSubmitPending !== undefined && typeof v.autoSubmitPending !== "boolean") invalidStudent();
  const visible = v.answerStatus === "draft" || v.availability === "active" && v.timeLimitMinutes === null;
  if (visible ? v.questions.length !== v.questionCount || v.answers.length !== v.questions.length : v.questions.length !== 0 || v.answers.length !== 0) invalidStudent();
  if (new Set(v.questions.map(q=>q.paperItemId)).size !== v.questions.length || new Set(v.answers.map(a=>a.paperItemId)).size !== v.answers.length) invalidStudent();
  v.questions.forEach((q,i)=>{ assertQuestion(q,i+1); const a=v.answers.find(a=>a.paperItemId===q.paperItemId); if (!a) invalidStudent(); assertAnswer(a,q); });
  if (v.answerStatus === "not_started") { if (!v.readOnly || v.canSave || v.canSubmit || v.canStart !== (v.availability === "active") || v.startedAt !== null || v.savedAt !== null || v.answers.some(a=>a.answerId!==null || a.version!==0)) invalidStudent(); }
  else if (!timeToken(v.startedAt) || !nullableTime(v.savedAt) || !nullableTime(v.effectiveDeadlineAt) || typeof v.autoSubmitPending !== "boolean" || v.canStart || v.readOnly === v.canSave || v.canSave !== v.canSubmit || (v.taskStatus === "closed" || v.availability === "expired" || v.autoSubmitPending) && !v.readOnly) invalidStudent();
}
export function assertSaved(value:unknown,q:StudentQuestion): asserts value is SavedAnswer { privateFields(value); only(value,["answerId","paperItemId","answerContent","version","savedAt"]); const a=value as SavedAnswer; assertAnswer(a,q); if (!a.answerId || a.version < 1 || !timeToken(a.savedAt)) invalidStudent(); }
export function assertPage(value: unknown, filters: StudentFilters): asserts value is StudentPage {
  privateFields(value);
  only(value, ["items", "page", "pageSize", "total", "serverNow"]);
  const p = value as StudentPage;
  if (!p || !timeToken(p.serverNow) || !Array.isArray(p.items) || p.page !== filters.page || p.pageSize !== filters.pageSize
    || !integer(p.total) || p.items.length > p.pageSize || new Set(p.items.map(t => t.taskId)).size !== p.items.length) invalidStudent();
  const summaryKeys = ["taskId", "taskStudentId", "title", "paperTitle", "subject", "taskStatus", "answerStatus", "publishedAt",
    "questionCount", "fullScore", "submittedAt", "opensAt", "closesAt", "timeLimitMinutes", "availability", "effectiveDeadlineAt", "autoSubmitPending"];
  if (filters.includeInstructions) summaryKeys.push("instructions");
  for (const task of p.items) {
    only(task, summaryKeys);
    if (!validId(task.taskId) || !validId(task.taskStudentId) || !text(task.title, 1, 200) || !text(task.paperTitle, 1, 200)
      || !text(task.subject, 1, 64) || !["open", "closed"].includes(task.taskStatus)
      || !["not_started", "draft", "submitted"].includes(task.answerStatus) || !timeToken(task.publishedAt)
      || !integer(task.questionCount, 1, 999) || typeof task.fullScore !== "number" || !Number.isFinite(task.fullScore) || task.fullScore <= 0
      || !nullableTime(task.submittedAt) || !nullableTime(task.effectiveDeadlineAt) || typeof task.autoSubmitPending !== "boolean"
      || (task.answerStatus === "submitted") !== (task.submittedAt !== null)
      || (filters.includeInstructions && !text(task.instructions))) invalidStudent();
    assertTiming(task, p.serverNow);
  }
}
