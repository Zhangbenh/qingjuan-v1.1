import type { TaskDetail, TaskProgress } from '../src/live/tasks/types';
import type { GradeInput, GradeResult, GradingQueue, QueueFilters, QuestionQueueItem, StudentQueueItem, StudentSnapshot, Submission, TeacherAnswer } from '../src/live/grading/types';
import { clone } from '../src/live/grading/model';
import { task, time, newer, uuid } from './task-support';
export { uuid, time, newer };
export const gradingOwner = `${uuid(1)}:teacher`;
export function gradingFixture() {
  const t: TaskDetail = task();
  t.questions.push({ paperItemId: uuid(12), order: 2, questionType: 'essay', score: 7 });
  t.paper.questionCount = 2; t.paper.fullScore = 12;
  const answers: TeacherAnswer[] = [];
  for (let index = 0; index < 2; index++) {
    const student: StudentSnapshot = { studentId: uuid(51 + index), name: `学生${index + 1}`, number: `00${index + 1}`, classId: t.classes[0]!.classId, className: t.classes[0]!.name, schoolYear: t.classes[0]!.schoolYear, gradeLevel: t.classes[0]!.gradeLevel };
    for (const item of t.questions) answers.push({ answerId: uuid(101 + index * 10 + item.order), taskId: t.taskId, taskStudentId: uuid(41 + index), paperItemId: item.paperItemId, student, order: item.order, question: { questionType: 'essay', subject: '科学', stem: [{ type: 'text', text: `第${item.order}题：解释实验现象。` }], options: [], blankCount: 0, referenceAnswer: '给出证据并解释。', rubric: '依据证据评分。', knowledgePointIds: [], knowledgeTags: [] }, fullScore: item.score, answerContent: `学生${index + 1}的第${item.order}题答案`, version: 1, score: null, comment: '', gradedBy: null, gradedAt: null, gradingSource: null, gradingDraft: null, updatedAt: time });
  }
  function progress(): TaskProgress {
    const completed = [uuid(41), uuid(42)].filter(id => answers.filter(a => a.taskStudentId === id).every(a => a.score !== null)).length;
    return { expected: 2, submitted: 2, pending: 2 - completed, graded: completed, questionCount: 2, pendingAnswers: answers.filter(a => a.score === null).length, gradedAnswers: answers.filter(a => a.score !== null).length };
  }
  t.progress = progress();
  function answer(id: string) { return clone(answers.find(a => a.answerId === id)!); }
  function submission(id: string): Submission {
    const own = answers.filter(a => a.taskStudentId === id), gradedCount = own.filter(a => a.score !== null).length;
    return clone({ taskId: t.taskId, taskStudentId: id, student: own[0]!.student, submittedAt: time, fullScore: t.paper.fullScore, questionCount: 2, gradedCount, gradingStatus: gradedCount === 2 ? 'graded' : 'pending', totalScore: gradedCount === 2 ? own.reduce((sum, a) => sum + a.score!, 0) : null, answers: own });
  }
  function mutate(kind: 'draft' | 'discard' | 'confirm', id: string, input: GradeInput | number): GradeResult {
    const a = answers.find(a => a.answerId === id)!;
    const expectedVersion = typeof input === 'number' ? input : input.expectedVersion;
    if (expectedVersion !== a.version) throw new Error(`fixture CAS mismatch ${expectedVersion} != ${a.version}`);
    if (kind === 'draft' && typeof input !== 'number') a.gradingDraft = { score: input.score, comment: input.comment, authorId: uuid(1), savedAt: newer };
    if (kind === 'discard') a.gradingDraft = null;
    if (kind === 'confirm' && typeof input !== 'number') Object.assign(a, { score: input.score, comment: input.comment, gradedBy: uuid(1), gradedAt: newer, gradingSource: 'teacher', gradingDraft: null });
    a.version++; a.updatedAt = newer; t.progress = progress();
    return { answer: clone(a), progress: progress() };
  }
  function queue(filters: QueueFilters): GradingQueue {
    const own = answers.filter(a => !filters.classId || a.student.classId === filters.classId);
    const submissions = [uuid(41), uuid(42)].map(submission).filter(s => !filters.classId || s.student.classId === filters.classId);
    const scoped = own.filter(a => filters.mode !== 'question' || a.paperItemId === filters.paperItemId);
    const counts = { submittedStudents: submissions.length, pendingStudents: submissions.filter(s => s.gradingStatus === 'pending').length, gradedStudents: submissions.filter(s => s.gradingStatus === 'graded').length, pendingAnswers: scoped.filter(a => a.score === null).length, gradedAnswers: scoped.filter(a => a.score !== null).length };
    const unfiltered: (StudentQueueItem | QuestionQueueItem)[] = filters.mode === 'student' ? submissions.map(s => ({ taskStudentId: s.taskStudentId, student: s.student, questionCount: s.questionCount, gradedQuestionCount: s.gradedCount, pendingQuestionCount: s.questionCount - s.gradedCount, totalScore: s.totalScore, submittedAt: s.submittedAt })) : scoped.map(a => ({ answerId: a.answerId, taskStudentId: a.taskStudentId, paperItemId: a.paperItemId, student: a.student, score: a.score, hasConfirmedGrade: a.score !== null, hasDraft: a.gradingDraft !== null, version: a.version, submittedAt: time }));
    const pending = (row: typeof unfiltered[number]) => 'pendingQuestionCount' in row ? row.pendingQuestionCount > 0 : !row.hasConfirmedGrade;
    const filtered = unfiltered.filter(row => filters.reviewStatus === 'all' || (filters.reviewStatus === 'pending' ? pending(row) : !pending(row)));
    const id = (row: typeof unfiltered[number]) => 'answerId' in row ? row.answerId : row.taskStudentId;
    const anchor = filters.after ? unfiltered.findIndex(row => id(row) === filters.after) : -1;
    let remaining = filters.after ? filtered.filter(row => unfiltered.indexOf(row) > anchor) : filtered;
    if (filters.after && filters.reviewStatus === 'pending' && !remaining.length && filtered.length) remaining = filtered;
    return clone({ mode: filters.mode, scope: { taskId: t.taskId, classId: filters.classId ?? null, paperItemId: filters.mode === 'question' ? filters.paperItemId ?? null : null, reviewStatus: filters.reviewStatus }, counts, totalItems: filtered.length, nextCursor: null, items: remaining.slice(0, filters.pageSize) }) as GradingQueue;
  }
  return { task: t, answers, progress, answer, submission, mutate, queue };
}
export type GradingFixture = ReturnType<typeof gradingFixture>;
