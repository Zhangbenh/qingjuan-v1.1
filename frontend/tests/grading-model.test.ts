import { beforeEach, describe, expect, it } from 'vitest';
import { assertGradeResult, assertQueue, assertSubmission, assertTeacherAnswer, clone, locationFromQuery, mutationMatches, parseScore, queryFromLocation } from '../src/live/grading/model';
import { clearGradingMemory, gradingGeneration, gradingIdentity, readGradingRecovery, retainGradingRecovery } from '../src/live/grading/memory';
import type { Mutation, TeacherAnswer } from '../src/live/grading/types';
import { gradingFixture, gradingOwner, newer, uuid } from './grading-support';

describe('阅卷得分与严格响应校验', () => {
  it('空草稿与明确0分不同，正式确认必须输入得分', () => {
    expect(parseScore('', 7)).toBeNull(); expect(() => parseScore('', 7, true)).toThrow();
    expect(parseScore('0', 7, true)).toBe(0); expect(parseScore('6.25', 7, true)).toBe(6.25);
  });
  it.each(['-1', '7.01', '1.001', '1e-2', 'NaN', 'Infinity', ' 1', '1 ', '.5', '0.000000001'])('拒绝不符合分值契约的输入 %s', value => {
    expect(() => parseScore(value, 7, true)).toThrow();
  });
  it('合法的已确认0分计入已阅，草稿不改变正式得分和进度', () => {
    const db = gradingFixture(), id = db.answers[0]!.answerId;
    const draft = db.mutate('draft', id, { score: 4, comment: '草稿', expectedVersion: 1 });
    expect(() => assertTeacherAnswer(draft.answer, db.task)).not.toThrow();
    expect(draft.answer.score).toBeNull(); expect(draft.progress.gradedAnswers).toBe(0);
    const confirmed = db.mutate('confirm', id, { score: 0, comment: '未给证据', expectedVersion: 2 });
    expect(() => assertTeacherAnswer(confirmed.answer, db.task)).not.toThrow();
    expect(confirmed.answer.score).toBe(0); expect(confirmed.progress.gradedAnswers).toBe(1);
    expect(confirmed.progress.graded).toBe(0);
  });
  it.each([0.000000001, 1.000000001, 3.001])('响应中拒绝超过两位小数的正式分或草稿分 %s', score => {
    const db = gradingFixture(), a = db.answers[0]!;
    const formal: TeacherAnswer = { ...clone(a), score, gradedAt: newer, gradedBy: uuid(1), gradingSource: 'teacher' };
    expect(() => assertTeacherAnswer(formal, db.task)).toThrow();
    const draft = { ...clone(a), gradingDraft: { score, comment: '', savedAt: newer, authorId: uuid(1) } };
    expect(() => assertTeacherAnswer(draft, db.task)).toThrow();
  });
  it.each([
    { gradedAt: 'invalid', gradedBy: uuid(1), gradingSource: 'teacher' },
    { gradedAt: null, gradedBy: uuid(1), gradingSource: 'teacher' },
    { gradedAt: newer, gradedBy: null, gradingSource: 'teacher' },
    { gradedAt: 'invalid', gradedBy: null, gradingSource: 'auto' },
    { gradedAt: newer, gradedBy: uuid(1), gradingSource: 'auto' },
  ])('拒绝不完整或矛盾的正式评分元数据 %#', patch => {
    const db = gradingFixture(); expect(() => assertTeacherAnswer({ ...db.answers[0], score: 0, ...patch }, db.task)).toThrow();
  });
  it('拒绝额外泄漏字段、跨学生/题目/班级和重复整卷答案', () => {
    const db = gradingFixture(), a = db.answers[0]!;
    expect(() => assertTeacherAnswer({ ...a, studentPassword: 'secret' }, db.task)).toThrow();
    expect(() => assertTeacherAnswer(a, db.task, { taskStudentId: uuid(42) })).toThrow();
    expect(() => assertTeacherAnswer(a, db.task, { paperItemId: uuid(12) })).toThrow();
    expect(() => assertTeacherAnswer(a, db.task, { classId: uuid(999) })).toThrow();
    const s = db.submission(a.taskStudentId); s.answers[1] = clone(s.answers[0]!);
    expect(() => assertSubmission(s, db.task, a.taskStudentId)).toThrow();
  });
  it('响应版本必须恰好加一且绑定原操作，不能把别题或旧确认当作成功', () => {
    const db = gradingFixture(), a = db.answers[0]!;
    const mutation: Mutation = { kind: 'draft', answerId: a.answerId, taskStudentId: a.taskStudentId, paperItemId: a.paperItemId, score: null, comment: '待确认', expectedVersion: 1, revision: 1 };
    const result = db.mutate('draft', a.answerId, { score: null, comment: '待确认', expectedVersion: 1 });
    expect(() => assertGradeResult(result, db.task, mutation, uuid(1))).not.toThrow();
    expect(mutationMatches(result.answer, mutation, uuid(2))).toBe(false);
    result.answer.version = 3; expect(() => assertGradeResult(result, db.task, mutation, uuid(1))).toThrow();
    result.answer.version = 2; result.answer.answerId = db.answers[1]!.answerId;
    expect(() => assertGradeResult(result, db.task, mutation, uuid(1))).toThrow();
  });
  it('整卷分数和待阅状态必须与逐题评分一致，不能把待阅当成0分', () => {
    const db = gradingFixture(), id = db.answers[0]!.taskStudentId;
    const s = db.submission(id); s.totalScore = 0; expect(() => assertSubmission(s, db.task, id)).toThrow();
    for (const a of db.answers.filter(a => a.taskStudentId === id)) db.mutate('confirm', a.answerId, { score: 0, comment: '', expectedVersion: 1 });
    const zero = db.submission(id); expect(() => assertSubmission(zero, db.task, id)).not.toThrow();
    zero.totalScore = 1; expect(() => assertSubmission(zero, db.task, id)).toThrow();
  });
  it('队列严格匹配模式、班级、题目和筛选，不接收重复作答', () => {
    const db = gradingFixture(), filters = { mode: 'question' as const, paperItemId: uuid(11), reviewStatus: 'pending' as const, pageSize: 20 };
    const q = db.queue(filters); expect(() => assertQueue(q, db.task, filters)).not.toThrow();
    q.scope.paperItemId = uuid(12); expect(() => assertQueue(q, db.task, filters)).toThrow();
    const duplicate = db.queue(filters); duplicate.items[1] = clone(duplicate.items[0]!);
    expect(() => assertQueue(duplicate, db.task, filters)).toThrow();
  });
  it('网址只保留合法位置，after与cursor互斥并保留页大小', () => {
    const loc = locationFromQuery({ mode: 'question', reviewStatus: 'all', pageSize: '35', paperItemId: uuid(11), after: uuid(41), cursor: 'opaque' });
    expect(loc).toMatchObject({ mode: 'question', reviewStatus: 'all', pageSize: 35, after: uuid(41) });
    expect(loc.cursor).toBeUndefined(); expect(queryFromLocation(loc).pageSize).toBe('35');
    expect(locationFromQuery({ mode: 'bad', pageSize: '101', after: 'bad' })).toEqual({ mode: 'student', reviewStatus: 'pending', pageSize: 20 });
  });
});

describe('阅卷恢复按身份代次隔离', () => {
  beforeEach(clearGradingMemory);
  it('同一教师会话恢复时复制数据，切换教师清仓且旧回调不能复活', () => {
    const db = gradingFixture(), baseline = db.answers[0]!; gradingIdentity(gradingOwner);
    const generation = gradingGeneration();
    const recovery = { baseline, scoreInput: '0', comment: '本地草稿', revision: 1, savedRevision: 0, unknown: null };
    retainGradingRecovery(gradingOwner, db.task.taskId, baseline.answerId, recovery, generation);
    gradingIdentity(null); gradingIdentity(gradingOwner);
    const restored = readGradingRecovery(gradingOwner, db.task.taskId, baseline.answerId)!;
    expect(restored.comment).toBe('本地草稿'); restored.comment = '外部改动';
    expect(readGradingRecovery(gradingOwner, db.task.taskId, baseline.answerId)!.comment).toBe('本地草稿');
    gradingIdentity(`${uuid(2)}:teacher`);
    retainGradingRecovery(gradingOwner, db.task.taskId, baseline.answerId, recovery, generation);
    expect(readGradingRecovery(gradingOwner, db.task.taskId, baseline.answerId)).toBeNull();
  });
});
