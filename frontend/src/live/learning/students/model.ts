import { LiveApiError } from "../../http";
import { validId } from "../../papers/model";
import { timeToken } from "../../tasks/model";
import { compareInstants, sameInstant } from "../../tasks/timing";
import type { LearningClass, LearningClassOption, LearningStudent, LearningStudentClassPage, LearningStudentPage, StudentAnalysisFilters, StudentFilters, StudentKnowledgePerformance, StudentLearningAnalysis, StudentLearningTask, StudentPointAnswerFilters, StudentPointAnswerPage } from "./types";
export function invalidStudentAnalysis(): never { throw new LiveApiError(200, "INVALID_RESPONSE", "学生分析数据不完整、统计不一致或对象不匹配，请重新读取核对。"); }
const integer = (value: unknown, minimum = 0, maximum = Number.MAX_SAFE_INTEGER): value is number => typeof value === "number" && Number.isSafeInteger(value) && value >= minimum && value <= maximum;
const words = (value: unknown, minimum = 1, maximum = 200): value is string => typeof value === "string" && Array.from(value).length >= minimum && Array.from(value).length <= maximum;
const number = (value: unknown, positive = false): value is number => typeof value === "number" && Number.isFinite(value) && value >= (positive ? .01 : 0) && Math.abs(value * 100 - Math.round(value * 100)) < Math.max(.00001, Math.abs(value) * Number.EPSILON * 200);
const percent = (value: unknown): value is number => number(value) && value <= 100;
function only(value: unknown, keys: string[]) { if (!value || typeof value !== "object" || Array.isArray(value) || Object.keys(value).some(key => !keys.includes(key))) invalidStudentAnalysis(); }
export function assertPointAnswerPage(value: unknown, filters: StudentPointAnswerFilters): asserts value is StudentPointAnswerPage {
  only(value, ["items", "page", "pageSize", "total", "revision"]);
  const result = value as StudentPointAnswerPage;
  if (result.page !== filters.page || result.pageSize !== filters.pageSize || !integer(result.total) ||
      typeof result.revision !== "string" || !/^[a-f0-9]{64}$/.test(result.revision) ||
      !Array.isArray(result.items) || result.items.length > result.pageSize || result.items.length > result.total)
    invalidStudentAnalysis();
  const ids = new Set<string>();
  for (const item of result.items) {
    only(item, ["answerId", "taskId", "taskStudentId", "paperItemId", "taskTitle", "submittedAt", "order", "score", "fullScore", "hasAnswer"]);
    if (![item.answerId, item.taskId, item.taskStudentId, item.paperItemId].every(validId) || ids.has(item.answerId) ||
        !words(item.taskTitle, 1, 200) || !timeToken(item.submittedAt) || !integer(item.order, 1) ||
        !number(item.fullScore, true) || (item.score !== null && (!number(item.score) || item.score > item.fullScore)) ||
        typeof item.hasAnswer !== "boolean" ||
        (filters.mode === "all" ? !item.hasAnswer : item.score === null || item.score >= item.fullScore))
      invalidStudentAnalysis();
    ids.add(item.answerId);
  }
}
function classroom(value: LearningClass) { only(value, ["classId", "name", "schoolYear", "gradeLevel"]); if (!validId(value.classId) || !words(value.name, 1, 80) || !/^\d{4}-\d{4}$/.test(value.schoolYear) || Number(value.schoolYear.slice(5)) !== Number(value.schoolYear.slice(0, 4)) + 1 || !integer(value.gradeLevel, 1, 12)) invalidStudentAnalysis(); }
function classOption({ current, historical, ...item }: LearningClassOption) {
  classroom(item);
  if (typeof current !== "boolean" || typeof historical !== "boolean" || !(current || historical)) invalidStudentAnalysis();
}
export function assertLearningStudent(value: unknown): asserts value is LearningStudent {
  only(value, ["studentId", "name", "number", "identitySource", "currentClass", "historicalClass", "lastTaskAt", "lastSubject"]); const student = value as LearningStudent;
  if (!validId(student.studentId) || !words(student.name, 1, 80) || !words(student.number, 1, 32) || !["current", "history"].includes(student.identitySource)) invalidStudentAnalysis();
  if (student.currentClass !== null) classroom(student.currentClass);
  if (student.historicalClass !== null) classroom(student.historicalClass);
  if ((student.identitySource === "current") !== (student.currentClass !== null) || student.identitySource === "history" && student.historicalClass === null || (student.lastTaskAt === null ? student.lastSubject !== null || student.historicalClass !== null : !timeToken(student.lastTaskAt) || !words(student.lastSubject, 1, 64) || student.historicalClass === null)) invalidStudentAnalysis();
}
export function assertStudentPage(value: unknown, filters: StudentFilters): asserts value is LearningStudentPage {
  try {
    only(value, ["items", "classes", "subjects", "page", "pageSize", "total", "asOf"]); const page = value as LearningStudentPage;
    if (!timeToken(page.asOf) || page.page !== filters.page || page.pageSize !== filters.pageSize || !integer(page.total) || !Array.isArray(page.items) || page.items.length > page.pageSize || page.items.length > page.total || new Set(page.items.map(student => student.studentId)).size !== page.items.length || !Array.isArray(page.classes) || !Array.isArray(page.subjects) || new Set(page.subjects).size !== page.subjects.length || !page.subjects.every(subject => words(subject, 1, 64))) invalidStudentAnalysis();
    page.items.forEach(assertLearningStudent);
    if (new Set(page.classes.map(group => group.classId)).size !== page.classes.length) invalidStudentAnalysis();
    page.classes.forEach(classOption);
  } catch { invalidStudentAnalysis(); }
}
export function assertStudentClassPage(value: unknown, filters: StudentFilters): asserts value is LearningStudentClassPage {
  try {
    only(value, ["groups", "classes", "subjects", "subject", "page", "pageSize", "total", "asOf"]);
    const { groups, subject, ...page } = value as LearningStudentClassPage;
    assertStudentPage({ ...page, items: [] }, filters);
    if (filters.subject ? subject !== filters.subject : subject === null ? page.subjects.length !== 0 : !page.subjects.includes(subject)) invalidStudentAnalysis();
    if (!Array.isArray(groups) || groups.length > page.pageSize || groups.length > page.total) invalidStudentAnalysis();
    const classIds = new Set(page.classes.map(group => group.classId)), seenClasses = new Set(), seenStudents = new Set();
    for (const group of groups) {
      only(group, ["class", "students"]);
      classOption(group.class);
      const { classId } = group.class;
      if (!classIds.has(classId) || seenClasses.has(classId) || (filters.classId && filters.classId !== classId) || !Array.isArray(group.students) || !group.students.length) invalidStudentAnalysis();
      seenClasses.add(classId);
      for (const card of group.students) {
        only(card, ["student", "recent"]);
        const { student, recent } = card;
        assertLearningStudent(student);
        if (seenStudents.has(student.studentId) || (student.currentClass ?? student.historicalClass)?.classId !== classId) invalidStudentAnalysis();
        seenStudents.add(student.studentId);
        only(recent, ["scoreRate", "gradedCount", "status"]);
        if (recent.status === "graded") {
          if (!percent(recent.scoreRate) || !integer(recent.gradedCount, 1, 3)) invalidStudentAnalysis();
        } else if (!["pending", "unsubmitted", "no_task"].includes(recent.status) || recent.scoreRate !== null || recent.gradedCount !== 0) {
          invalidStudentAnalysis();
        }
      }
    }
  } catch { invalidStudentAnalysis(); }
}
function task(value: StudentLearningTask, studentId: string, filters: StudentAnalysisFilters) {
  only(value, ["taskId", "taskStudentId", "title", "paperId", "paperTitle", "subject", "publishedAt", "student", "answerStatus", "gradingStatus", "submittedAt", "questionCount", "gradedCount", "fullScore", "totalScore", "scoreRate"]);
  if (!validId(value.taskId) || !validId(value.taskStudentId) || !validId(value.paperId) || !words(value.title) || !words(value.paperTitle) || value.subject !== filters.subject || !timeToken(value.publishedAt) || compareInstants(value.publishedAt, filters.from)! < 0 || compareInstants(value.publishedAt, filters.to)! >= 0 || !integer(value.questionCount, 1, 999) || !integer(value.gradedCount, 0, value.questionCount) || !number(value.fullScore, true)) invalidStudentAnalysis();
  only(value.student, ["studentId", "name", "number", "classId", "className", "schoolYear", "gradeLevel"]);
  const s = value.student; if (s.studentId !== studentId || !words(s.name, 1, 80) || !words(s.number, 1, 32)) invalidStudentAnalysis(); classroom({ classId: s.classId, name: s.className, schoolYear: s.schoolYear, gradeLevel: s.gradeLevel });
  if (!["not_started", "draft", "submitted"].includes(value.answerStatus)) invalidStudentAnalysis();
  if (value.answerStatus !== "submitted") { if (value.gradingStatus !== "not_submitted" || value.gradedCount !== 0 || value.totalScore !== null || value.scoreRate !== null || value.submittedAt !== null) invalidStudentAnalysis(); }
  else {
    if (!timeToken(value.submittedAt)) invalidStudentAnalysis();
    if (value.gradedCount === value.questionCount) { if (value.gradingStatus !== "graded" || !number(value.totalScore) || value.totalScore > value.fullScore || !percent(value.scoreRate) || Math.abs(value.scoreRate - value.totalScore / value.fullScore * 100) > .005001) invalidStudentAnalysis(); }
    else if (value.gradingStatus !== "pending" || value.totalScore !== null || value.scoreRate !== null) invalidStudentAnalysis();
  }
}
function assertRecentGrades(data: StudentLearningAnalysis, filters: StudentAnalysisFilters) {
  const recent = data.recent;
  only(recent, ["averageRate", "items"]);
  if (!Array.isArray(recent.items) || recent.items.length !== Math.min(data.stats.graded, 6) || new Set(recent.items.map(item => item.taskId)).size !== recent.items.length) invalidStudentAnalysis();
  recent.items.forEach((item, index) => {
    only(item, ["taskId", "title", "publishedAt", "totalScore", "fullScore", "scoreRate"]);
    if (!validId(item.taskId) || !words(item.title) || !timeToken(item.publishedAt) || compareInstants(item.publishedAt, filters.from)! < 0 || compareInstants(item.publishedAt, filters.to)! >= 0 || !number(item.fullScore, true) || !number(item.totalScore) || item.totalScore > item.fullScore || !percent(item.scoreRate) || Math.abs(item.scoreRate - item.totalScore / item.fullScore * 100) > .005001) invalidStudentAnalysis();
    const prior = recent.items[index - 1];
    if (prior) {
      const order = compareInstants(prior.publishedAt, item.publishedAt)!;
      if (order < 0 || order === 0 && prior.taskId >= item.taskId) invalidStudentAnalysis();
    }
  });
  const latest = recent.items.slice(0, 3);
  const average = latest.reduce((sum, item) => sum + item.totalScore / item.fullScore * 100, 0) / latest.length;
  if (latest.length ? !percent(recent.averageRate) || Math.abs(recent.averageRate - average) > .005001 : recent.averageRate !== null) invalidStudentAnalysis();
}
function assertRecentLossPoints(losses: StudentLearningAnalysis["recentLossPoints"], nodes: Map<string, StudentKnowledgePerformance>) {
  if (!Array.isArray(losses) || losses.length > 10 || new Set(losses.map(item => item.nodeId)).size !== losses.length) invalidStudentAnalysis();
  losses.forEach((item, index) => {
    only(item, ["nodeId", "lossCount", "lostScore"]);
    const node = nodes.get(item.nodeId);
    if (node?.nodeType !== "point" || !integer(item.lossCount, 1, node.answerCount) || !number(item.lostScore, true) || item.lostScore > node.fullScoreSum - node.scoreSum + .005) invalidStudentAnalysis();
    const prior = losses[index - 1];
    if (prior && (prior.lossCount < item.lossCount || prior.lossCount === item.lossCount && (prior.lostScore < item.lostScore || prior.lostScore === item.lostScore && prior.nodeId >= item.nodeId))) invalidStudentAnalysis();
  });
}
export function assertStudentAnalysis(value: unknown, studentId: string, filters: StudentAnalysisFilters): asserts value is StudentLearningAnalysis {
  try {
    only(value, ["student", "scope", "asOf", "stats", "recent", "recentLossPoints", "knowledgeCoverage", "knowledge", "items", "page", "pageSize", "total"]); const data = value as StudentLearningAnalysis;
    assertLearningStudent(data.student); only(data.scope, ["studentId", "subject", "from", "to"]);
    if (data.student.studentId !== studentId || data.scope.studentId !== studentId || data.scope.subject !== filters.subject || !sameInstant(data.scope.from, filters.from) || !sameInstant(data.scope.to, filters.to) || !timeToken(data.asOf) || data.page !== filters.page || data.pageSize !== filters.pageSize || !integer(data.total)) invalidStudentAnalysis();
    only(data.stats, ["assigned", "submitted", "pending", "graded", "averageRate"]); const s = data.stats;
    if (![s.assigned, s.submitted, s.pending, s.graded].every(value => integer(value)) || s.assigned !== data.total || s.submitted > s.assigned || s.pending + s.graded !== s.submitted || (s.graded === 0 ? s.averageRate !== null : !percent(s.averageRate))) invalidStudentAnalysis();
    assertRecentGrades(data, filters);
    only(data.knowledgeCoverage, ["gradedAnswers", "classifiedAnswers", "unclassifiedAnswers", "unclassifiedTasks"]); const c = data.knowledgeCoverage;
    if (!Object.values(c).every(value => integer(value)) || c.classifiedAnswers + c.unclassifiedAnswers !== c.gradedAnswers || c.unclassifiedTasks > s.submitted || c.unclassifiedTasks > c.unclassifiedAnswers) invalidStudentAnalysis();
    if (!Array.isArray(data.items) || data.items.length > data.pageSize || data.items.length > data.total || new Set(data.items.map(item => item.taskId)).size !== data.items.length || new Set(data.items.map(item => item.taskStudentId)).size !== data.items.length || !Array.isArray(data.knowledge) || new Set(data.knowledge.map(node => node.nodeId)).size !== data.knowledge.length) invalidStudentAnalysis();
    data.items.forEach((item, index) => { task(item, studentId, filters); const prior = data.items[index - 1]; if (prior) { const order = compareInstants(prior.publishedAt, item.publishedAt)!; if (order < 0 || order === 0 && prior.taskId >= item.taskId) invalidStudentAnalysis(); } });
    if (data.items.filter(item => item.answerStatus === "submitted").length > s.submitted || data.items.filter(item => item.gradingStatus === "graded").length > s.graded) invalidStudentAnalysis();
    if (!Array.isArray(data.knowledge) || new Set(data.knowledge.map(node => node.nodeId)).size !== data.knowledge.length) invalidStudentAnalysis();
    const nodes = new Map(data.knowledge.map(node => [node.nodeId, node])); const levels = ["book", "unit", "lesson", "point"];
    data.knowledge.forEach(node => {
      only(node, ["nodeId", "nodeType", "parentId", "name", "sortOrder", "scoreSum", "fullScoreSum", "rate", "answerCount", "taskCount"]);
      if (!validId(node.nodeId) || !levels.includes(node.nodeType) || !words(node.name, 1, 50) || !integer(node.sortOrder, 1) || !number(node.scoreSum) || !number(node.fullScoreSum, true) || node.scoreSum > node.fullScoreSum || !percent(node.rate) || Math.abs(node.rate - node.scoreSum / node.fullScoreSum * 100) > .005001 || !integer(node.answerCount, 1, c.classifiedAnswers) || !integer(node.taskCount, 1, s.submitted) || node.taskCount > node.answerCount) invalidStudentAnalysis();
      const parent = node.parentId === null ? null : nodes.get(node.parentId); if (node.nodeType === "book" ? node.parentId !== null : !parent || levels.indexOf(parent.nodeType) !== levels.indexOf(node.nodeType) - 1) invalidStudentAnalysis();
    });
    assertRecentLossPoints(data.recentLossPoints, nodes);
    if ((c.classifiedAnswers === 0) !== (data.knowledge.length === 0)) invalidStudentAnalysis();
  } catch { invalidStudentAnalysis(); }
}
export function trendTasks<T extends Pick<StudentLearningTask, "publishedAt" | "taskId">>(items: T[]) { return [...items].sort((a, b) => compareInstants(a.publishedAt, b.publishedAt)! || a.taskId.localeCompare(b.taskId)); }
export const knowledgeLabels: Record<StudentKnowledgePerformance["nodeType"], string> = { book: "册书", unit: "单元", lesson: "课时", point: "具体知识点" };
