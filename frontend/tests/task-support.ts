import type { PublishBody, TaskDetail, CollectionPage } from "../src/live/tasks/types";
import { availabilityAt } from "../src/live/tasks/timing";
import type { PaperDetail } from "../src/live/papers/types";
export const uuid = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
export const time = "2026-11-11T01:00:00.123456Z", newer = "2026-11-11T01:01:00.654321Z";
export function paper(status: PaperDetail["status"] = "draft"): PaperDetail {
  return { id: uuid(10), title: "科学试卷", subject: "科学", description: "试卷说明", status, createdBy: uuid(1), createdAt: time, updatedAt: time, questionCount: 1, fullScore: 5, allowedActions: status === "draft" ? ["read", "edit", "copy", "archive", "delete"] : status === "locked" ? ["read", "copy", "archive"] : ["read", "copy"], items: [{ paperItemId: uuid(11), sourceQuestionId: null, order: 1, score: 5, content: { questionType: "essay", subject: "科学", stem: [{ type: "text", text: "题干" }], options: [], blankCount: 0, referenceAnswer: "参考", rubric: "按证据评分", knowledgePointIds: [], knowledgeTags: [] } }] };
}
export function body(): PublishBody { return { opensAt: null, closesAt: null, timeLimitMinutes: null, requestId: uuid(20), paperId: uuid(10), expectedPaperUpdatedAt: time, classIds: [uuid(30)], title: "科学周练", instructions: "独立作答" }; }
export function task(input = body()): TaskDetail {
  const p = paper("locked"); const { items: _, createdBy: __, ...summary } = p;
  return { opensAt: input.opensAt, closesAt: input.closesAt, timeLimitMinutes: input.timeLimitMinutes, serverNow: time, availability: availabilityAt({ ...input, status: "open" }, Date.parse(time)), taskId: input.requestId, paperId: input.paperId, title: input.title, paperTitle: p.title, subject: p.subject, status: "open", publishedAt: time, closedAt: null, classes: input.classIds.map((classId, i) => ({ classId, name: `验证${i + 1}班`, schoolYear: "2026-2027", gradeLevel: 5, expected: 2 })), progress: { expected: input.classIds.length * 2, submitted: 0, pending: 0, graded: 0, questionCount: 1, pendingAnswers: 0, gradedAnswers: 0 }, instructions: input.instructions, paper: summary, questions: [{ paperItemId: uuid(11), order: 1, questionType: "essay", score: 5 }], publishedBy: uuid(1) };
}
export function collection(t = task()): CollectionPage {
  return { scope: { taskId: t.taskId, classId: null }, page: 1, pageSize: 20, total: 2, progress: { ...t.progress, submitted: 1, graded: 1, gradedAnswers: 1 }, items: [
    { taskStudentId: uuid(41), student: { studentId: uuid(51), name: "零分学生", number: "001", classId: uuid(30), className: "验证1班", schoolYear: "2026-2027", gradeLevel: 5 }, answerStatus: "submitted", startedAt: time, savedAt: time, submittedAt: time, gradedCount: 1, questionCount: 1, gradingStatus: "graded", totalScore: 0 },
    { taskStudentId: uuid(42), student: { studentId: uuid(52), name: "未交学生", number: "002", classId: uuid(30), className: "验证1班", schoolYear: "2026-2027", gradeLevel: 5 }, answerStatus: "not_started", startedAt: null, savedAt: null, submittedAt: null, gradedCount: 0, questionCount: 1, gradingStatus: "not_submitted", totalScore: null },
  ] };
}
