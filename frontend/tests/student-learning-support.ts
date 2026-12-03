import type { LearningStudent, LearningStudentPage, StudentAnalysisFilters, StudentKnowledgePerformance, StudentLearningAnalysis, StudentLearningTask } from "../src/live/learning/students/types";
import type { Submission, TeacherAnswer } from "../src/live/grading/types";
import { task, time, uuid, collection } from "./task-support";
export { task, time, uuid };
export const studentId = uuid(51);
export const filters: StudentAnalysisFilters = { subject: "科学", from: "2026-11-01T00:00:00.000Z", to: "2026-11-18T00:00:00.000Z", page: 1, pageSize: 20 };
export function learningStudent(): LearningStudent { return { studentId, name: "零分学生", number: "001", identitySource: "current", currentClass: { classId: uuid(30), name: "当前1班", schoolYear: "2026-2027", gradeLevel: 5 }, historicalClass: { classId: uuid(30), name: "验证1班", schoolYear: "2026-2027", gradeLevel: 5 }, lastTaskAt: time, lastSubject: "科学" }; }
export function studentPage(): LearningStudentPage { const s = learningStudent(); return { items: [s], classes: [{ ...s.currentClass!, current: true, historical: true }], subjects: ["科学"], page: 1, pageSize: 20, total: 1, asOf: time }; }
export function learningTask(): StudentLearningTask { return { taskId: uuid(20), taskStudentId: uuid(41), title: "科学周练", paperId: uuid(10), paperTitle: "科学试卷", subject: "科学", publishedAt: time, student: collection().items[0]!.student, answerStatus: "submitted", gradingStatus: "graded", submittedAt: time, questionCount: 1, gradedCount: 1, fullScore: 5, totalScore: 0, scoreRate: 0 }; }
export function studentAnalysis(): StudentLearningAnalysis {
  const item = learningTask();
  const recent = { taskId: item.taskId, title: item.title, publishedAt: item.publishedAt, fullScore: item.fullScore, totalScore: 0, scoreRate: 0 };
  return { student: learningStudent(), scope: { studentId, subject: filters.subject, from: filters.from, to: filters.to }, asOf: time, stats: { assigned: 1, submitted: 1, pending: 0, graded: 1, averageRate: 0 }, recent: { averageRate: 0, items: [recent] }, recentLossPoints: [], knowledgeCoverage: { gradedAnswers: 1, classifiedAnswers: 0, unclassifiedAnswers: 1, unclassifiedTasks: 1 }, knowledge: [], items: [item], page: 1, pageSize: 20, total: 1 };
}
export function knowledgeResults(rates: number[]): Pick<StudentLearningAnalysis, "knowledge" | "knowledgeCoverage"> {
  const answerCount = rates.length;
  const scoreSum = Number(rates.reduce((sum, score) => sum + score, 0).toFixed(2));
  const nodes: StudentKnowledgePerformance[] = (["book", "unit", "lesson"] as const).map((nodeType, index) => ({
    nodeId: uuid(70 + index), nodeType, parentId: index ? uuid(69 + index) : null, name: nodeType, sortOrder: 1,
    scoreSum, fullScoreSum: answerCount * 100, rate: Number((scoreSum / answerCount).toFixed(2)), answerCount, taskCount: 1,
  }));
  rates.forEach((rate, index) => nodes.push({ nodeId: uuid(73 + index), nodeType: "point", parentId: uuid(72), name: `考点${index + 1}`,
    sortOrder: index + 1, scoreSum: rate, fullScoreSum: 100, rate, answerCount: 1, taskCount: 1 }));
  return { knowledge: nodes, knowledgeCoverage: { gradedAnswers: answerCount, classifiedAnswers: answerCount, unclassifiedAnswers: 0, unclassifiedTasks: 0 } };
}
export function teacherAnswer(): TeacherAnswer { return { taskId: uuid(20), answerId: uuid(61), taskStudentId: uuid(41), paperItemId: uuid(11), student: collection().items[0]!.student, order: 1, question: { questionType: "essay", subject: "科学", stem: [{ type: "text", text: "题干" }], options: [], blankCount: 0, referenceAnswer: "参考", rubric: "按证据评分", knowledgePointIds: [], knowledgeTags: [] }, fullScore: 5, answerContent: "学生已交的原始作答", version: 3, score: 0, comment: "正式零分", gradedBy: uuid(1), gradedAt: time, gradingSource: "teacher", gradingDraft: { score: 2, comment: "尚未确认", authorId: uuid(1), savedAt: time }, updatedAt: time }; }
export function submission(): Submission { const a = teacherAnswer(); return { taskId: a.taskId, taskStudentId: a.taskStudentId, student: a.student, submittedAt: time, fullScore: 5, questionCount: 1, gradedCount: 1, gradingStatus: "graded", totalScore: 0, answers: [a] }; }
