import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { effectScope, nextTick, reactive, ref, shallowRef, type EffectScope } from 'vue';
import { useGradingSidebar } from '../src/live/layout/grading-sidebar';
import { LiveApiError } from '../src/live/http';
import { clone } from '../src/live/grading/model';
import { clearGradingMemory, gradingIdentity, readGradingRecovery } from '../src/live/grading/memory';
import type { GradeInput, GradeResult, QueueFilters } from '../src/live/grading/types';
import { gradingFixture, gradingOwner, newer, uuid, type GradingFixture } from './grading-support';
const ctx = vi.hoisted(() => ({ session: {} as any, api: {} as any, route: {} as any, router: {} as any, context: {} as any, leave: null as any, update: null as any }));
vi.mock('vue-router', () => ({ useRoute: () => ctx.route, useRouter: () => ctx.router, onBeforeRouteLeave: (f: any) => { ctx.leave = f; }, onBeforeRouteUpdate: (f: any) => { ctx.update = f; } }));
vi.mock('../src/live/session', () => ({ useLiveSession: () => ctx.session }));
vi.mock('../src/live/grading/api', () => ({ useGradingApi: () => ctx.api }));
vi.mock('../src/live/tasks/detail-flow', () => ({ useTaskContext: () => ctx.context }));
import { useLiveGrading } from '../src/live/grading/flow';

let scope: EffectScope, db: GradingFixture;
async function settle() { for (let i = 0; i < 16; i++) { await Promise.resolve(); await nextTick(); } }
function deferred<T>() { let resolve!: (v: T) => void; const promise = new Promise<T>(r => { resolve = r; }); return { promise, resolve }; }
beforeEach(() => {
  vi.useFakeTimers(); vi.spyOn(console, 'warn').mockImplementation(() => {}); clearGradingMemory(); gradingIdentity(gradingOwner);
  db = gradingFixture(); scope = effectScope();
  ctx.session = reactive({ principalKey: gradingOwner, user: { id: uuid(1), role: 'teacher' }, scopeEpoch: 1, workspaceEpoch: 1, checking: false, error: '' });
  ctx.route = reactive({ params: { taskId: db.task.taskId }, query: {} });
  const navigate = async (target: { query: object }) => { ctx.route.query = { ...target.query }; };
  ctx.router = { push: vi.fn(navigate), replace: vi.fn(navigate) };
  ctx.context = { task: shallowRef(db.task), load: vi.fn(async () => {}) };
  ctx.api = {
    queue: vi.fn(async (_task: string, filters: QueueFilters) => db.queue(filters)),
    submission: vi.fn(async (_task: string, id: string) => db.submission(id)),
    answer: vi.fn(async (_task: string, id: string) => db.answer(id)),
    draft: vi.fn(async (_task: string, id: string, input: GradeInput) => db.mutate('draft', id, input)),
    discard: vi.fn(async (_task: string, id: string, version: number) => db.mutate('discard', id, version)),
    confirm: vi.fn(async (_task: string, id: string, input: GradeInput) => db.mutate('confirm', id, input)),
  };
});
afterEach(() => { scope.stop(); vi.restoreAllMocks(); vi.useRealTimers(); });
async function ready(query: object = {}) { ctx.route.query = query; const f = scope.run(() => useLiveGrading())!; await settle(); expect(f.current.value, f.error.value || f.queueError.value).not.toBeNull(); return f; }

describe('分析核查进入阅卷后的返回位置', () => {
  it('学生分析来源在规范网址、切题和模式切换后保留，不进入队列参数', async () => {
    const p = new URLSearchParams({ subject: '科学', from: '2026-08-20T16:00:00Z', to: '2026-11-18T16:00:00Z', page: '2', pageSize: '20', knowledgePage: '1', taskId: db.task.taskId, answerId: db.answers[0]!.answerId });
    const target = `/live/teacher/learning/students/${db.answers[0]!.student.studentId}?${p}`;
    const f = await ready({ reviewStatus: 'all', studentAnalysisReturn: target });
    expect(f.studentAnalysisReturn.value).toBe(target); expect(f.analysisReturn.value).toBeNull();
    expect(ctx.api.queue.mock.calls[0]![1]).not.toHaveProperty('studentAnalysisReturn');
    await f.selectAnswer(db.answers[1]!); await settle();
    expect(ctx.route.query.studentAnalysisReturn).toBe(target);
    await f.changeContext({ mode: 'question', paperItemId: uuid(11) }); await settle();
    expect(ctx.route.query.studentAnalysisReturn).toBe(target);
  });
  it('原单次分析来源优先，未知学生返回地址不开放操作', async () => {
    const original = `/live/teacher/tasks/${db.task.taskId}/analysis?view=matrix`;
    const f = await ready({ analysisReturn: original, studentAnalysisReturn: 'https://example.com' });
    expect(f.analysisReturn.value).toBe(original); expect(f.studentAnalysisReturn.value).toBeNull();
    expect(ctx.route.query).not.toHaveProperty('studentAnalysisReturn');
    await f.returnToStudentAnalysis(); expect(ctx.router.push).not.toHaveBeenCalled();
  });
  it('规范网址与切题继续保留合法analysisReturn，不将它作为队列筛选', async () => {
    const target = `/live/teacher/tasks/${db.task.taskId}/analysis?view=matrix&page=2&pageSize=20&questionPage=1&answerId=${db.answers[0]!.answerId}`;
    const f = await ready({ reviewStatus: 'all', analysisReturn: target });
    expect(f.analysisReturn.value).toBe(target);
    expect(ctx.route.query.analysisReturn).toBe(target);
    expect(ctx.api.queue.mock.calls[0]![1]).not.toHaveProperty('analysisReturn');
    await f.selectAnswer(db.answers[1]!); await settle();
    expect(ctx.route.query.analysisReturn).toBe(target);
    expect(f.current.value!.answerId).toBe(db.answers[1]!.answerId);
  });
  it('恶意外部返回参数在规范网址时移除，不开放返回操作', async () => {
    const f = await ready({ analysisReturn: 'https://example.com' });
    expect(f.analysisReturn.value).toBeNull();
    expect(ctx.route.query).not.toHaveProperty('analysisReturn');
    await f.returnToAnalysis(); expect(ctx.router.push).not.toHaveBeenCalled();
  });
});

describe('评分草稿、正式确认与串行写入', () => {
  it('停顿1秒自动A44，先采用草稿ACK新版本再A46，0分得到正式确认', async () => {
    const f = await ready(), id = f.current.value!.answerId;
    f.edit('score', '0'); f.edit('comment', '缺少证据');
    await vi.advanceTimersByTimeAsync(999); expect(ctx.api.draft).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1); expect(ctx.api.draft).toHaveBeenCalledTimes(1);
    expect(f.localDirty.value).toBe(false); expect(f.hasDraft.value).toBe(true); expect(f.current.value!.score).toBeNull();
    await f.confirmGrade();
    expect(ctx.api.confirm).toHaveBeenCalledWith(db.task.taskId, id, { score: 0, comment: '缺少证据', expectedVersion: 2 });
    expect(f.current.value!.version).toBe(3); expect(f.current.value!.score).toBe(0); expect(f.hasDraft.value).toBe(false);
    expect(db.progress().gradedAnswers).toBe(1);
  });
  it('三个同题保存并发等待同一个A44，不产生重叠请求或额外增版', async () => {
    const f = await ready(), wait = deferred<GradeResult>(), id = f.current.value!.answerId;
    ctx.api.draft.mockImplementationOnce(() => wait.promise); f.edit('score', '3');
    const first = f.saveDraft(), second = f.saveDraft(), third = f.saveDraft();
    expect(ctx.api.draft).toHaveBeenCalledTimes(1); expect(ctx.api.confirm).not.toHaveBeenCalled();
    wait.resolve(db.mutate('draft', id, { score: 3, comment: '', expectedVersion: 1 }));
    expect(await Promise.all([first, second, third])).toEqual([true, true, true]);
    expect(ctx.api.draft).toHaveBeenCalledTimes(1); expect(f.current.value!.version).toBe(2); expect(f.localDirty.value).toBe(false);
  });
  it('A44保存期间仍可继续编辑，旧ACK不覆盖新输入，后续保存使用新版本', async () => {
    const f = await ready(), wait = deferred<GradeResult>(), id = f.current.value!.answerId;
    ctx.api.draft.mockImplementationOnce(() => wait.promise); f.edit('score', '1'); const first = f.saveDraft();
    expect(f.canEdit.value).toBe(true); f.edit('score', '4'); f.edit('comment', '后续输入');
    wait.resolve(db.mutate('draft', id, { score: 1, comment: '', expectedVersion: 1 })); await first;
    expect(f.scoreInput.value).toBe('4'); expect(f.comment.value).toBe('后续输入'); expect(f.localDirty.value).toBe(true);
    await f.saveDraft(); expect(ctx.api.draft.mock.calls[1]![2]).toEqual({ score: 4, comment: '后续输入', expectedVersion: 2 });
    expect(f.current.value!.version).toBe(3); expect(f.localDirty.value).toBe(false); expect(ctx.api.confirm).not.toHaveBeenCalled();
  });
  it('A44在途时的放弃等旧ACK，丢弃排队草稿与计时器，再A45建立新版本栅栏', async () => {
    const f = await ready(), wait = deferred<GradeResult>(), id = f.current.value!.answerId;
    ctx.api.draft.mockImplementationOnce(() => wait.promise); f.edit('score', '3');
    const save = f.saveDraft(), queued = f.saveDraft(), discard = f.discardDraft();
    expect(ctx.api.discard).not.toHaveBeenCalled();
    wait.resolve(db.mutate('draft', id, { score: 3, comment: '', expectedVersion: 1 }));
    await Promise.all([save, queued, discard]); await vi.advanceTimersByTimeAsync(10_000);
    expect(ctx.api.draft).toHaveBeenCalledTimes(1); expect(ctx.api.discard).toHaveBeenCalledWith(db.task.taskId, id, 2);
    expect(f.current.value!.version).toBe(3); expect(f.hasDraft.value).toBe(false); expect(f.scoreInput.value).toBe('');
    expect(f.localDirty.value).toBe(false); expect(ctx.api.confirm).not.toHaveBeenCalled();
  });
  it('A45即使当前草稿NULL也增版，不改已确认0分或正式评语', async () => {
    const a = db.answers[0]!; db.mutate('confirm', a.answerId, { score: 0, comment: '正式评语', expectedVersion: 1 });
    const f = await ready({ reviewStatus: 'all' }); f.edit('comment', '未保存的新评语'); await f.discardDraft();
    expect(ctx.api.discard).toHaveBeenCalledWith(db.task.taskId, a.answerId, 2);
    expect(f.current.value).toMatchObject({ version: 3, score: 0, comment: '正式评语', gradingDraft: null, gradedAt: newer });
    expect(f.comment.value).toBe('正式评语'); expect(db.progress().gradedAnswers).toBe(1);
  });
  it('离开三选：取消不写，保存只A44，已有服务器草稿仍询问且放弃只A45', async () => {
    const f = await ready(); f.edit('score', '2');
    const cancel = f.allowSwitch(); expect(f.decision.visible.value).toBe(true); f.decision.settle('cancel'); expect(await cancel).toBe(false);
    expect(ctx.api.draft).not.toHaveBeenCalled(); expect(ctx.api.discard).not.toHaveBeenCalled();
    const save = f.allowSwitch(); f.decision.settle('save'); expect(await save).toBe(true);
    expect(ctx.api.draft).toHaveBeenCalledTimes(1); expect(f.hasDraft.value).toBe(true);
    const discard = f.allowSwitch(); expect(f.decision.visible.value).toBe(true); f.decision.settle('discard'); expect(await discard).toBe(true);
    expect(ctx.api.discard).toHaveBeenCalledTimes(1); expect(ctx.api.confirm).not.toHaveBeenCalled();
  });
  it('正式确认缺分时只保留可空草稿，不把空得分解释成0分', async () => {
    const f = await ready(); f.edit('comment', '待确定'); await f.confirmGrade();
    expect(ctx.api.draft).toHaveBeenCalledTimes(1); expect(ctx.api.confirm).not.toHaveBeenCalled();
    expect(f.current.value!.score).toBeNull(); expect(f.error.value).toContain('0分需明确填写');
  });
});

describe('登录核验期间的阅卷自动保存', () => {
  function verification() {
    const user = ctx.session.user;
    ctx.session.scopeEpoch++;
    ctx.session.user = null;
    ctx.session.checking = true;
    return () => {
      ctx.session.user = user;
      ctx.session.checking = false;
      ctx.session.error = '';
    };
  }

  it('同一账号核验跨过计时点后，尚未发出的草稿补存一次', async () => {
    const f = await ready(), id = f.current.value!.answerId;
    f.edit('comment', '核验期间保留');
    const finish = verification();
    await vi.advanceTimersByTimeAsync(1500);
    expect(ctx.api.draft).not.toHaveBeenCalled();
    expect(f.comment.value).toBe('核验期间保留');
    finish();
    await settle();
    await vi.advanceTimersByTimeAsync(3000);
    expect(ctx.api.draft).toHaveBeenCalledTimes(1);
    expect(db.answer(id)).toMatchObject({ version: 2, score: null, gradingDraft: { comment: '核验期间保留' } });
    expect(ctx.api.confirm).not.toHaveBeenCalled();
    expect(f.localDirty.value).toBe(false);
  });

  it('核验失败期间保留待保存输入，之后验证同一账号才补存', async () => {
    const f = await ready();
    f.edit('score', '3');
    const finish = verification();
    await vi.advanceTimersByTimeAsync(1500);
    ctx.session.error = '会话读取失败';
    ctx.session.checking = false;
    await settle();
    expect(ctx.api.draft).not.toHaveBeenCalled();
    expect(f.localDirty.value).toBe(true);
    ctx.session.scopeEpoch++;
    ctx.session.checking = true;
    await settle();
    finish();
    await settle();
    expect(ctx.api.draft).toHaveBeenCalledTimes(1);
    expect(f.localDirty.value).toBe(false);
  });

  it('换人后即使回到原账号，旧工作区也不能自动补存', async () => {
    const f = await ready();
    f.edit('comment', '私人评语');
    const finish = verification();
    await vi.advanceTimersByTimeAsync(1500);
    ctx.session.workspaceEpoch++;
    ctx.session.principalKey = `${uuid(2)}:teacher`;
    ctx.session.user = { id: uuid(2), role: 'teacher' };
    ctx.session.checking = false;
    await settle();
    ctx.session.workspaceEpoch++;
    ctx.session.principalKey = gradingOwner;
    finish();
    await vi.advanceTimersByTimeAsync(3000);
    expect(ctx.api.draft).not.toHaveBeenCalled();
    expect(f.canEdit.value).toBe(false);
  });

  it('放弃已暂停的草稿时取消补存，切题后也不会发送旧输入', async () => {
    const f = await ready(), old = f.current.value!.answerId;
    f.edit('comment', '这份输入需要丢弃');
    const finish = verification();
    await vi.advanceTimersByTimeAsync(1500);
    finish();
    expect(await f.discardDraft()).toBe(true);
    await f.selectAnswer(db.answers[1]!);
    await vi.advanceTimersByTimeAsync(3000);
    expect(f.current.value!.answerId).not.toBe(old);
    expect(ctx.api.draft).not.toHaveBeenCalled();
    expect(ctx.api.discard).toHaveBeenCalledTimes(1);
    expect(db.answer(old).gradingDraft).toBeNull();
  });

  it('补存用原来版本核对，其他页面已评分时保留冲突而不覆盖', async () => {
    const f = await ready(), id = f.current.value!.answerId;
    f.edit('comment', '本页评语');
    const finish = verification();
    await vi.advanceTimersByTimeAsync(1500);
    db.mutate('confirm', id, { score: 2, comment: '另一页正式评语', expectedVersion: 1 });
    ctx.api.draft.mockRejectedValueOnce(new LiveApiError(409, 'VERSION_CONFLICT', '旧版本'));
    finish();
    await settle();
    const recheck = verification();
    await settle();
    recheck();
    await vi.advanceTimersByTimeAsync(3000);
    expect(ctx.api.draft).toHaveBeenCalledExactlyOnceWith(db.task.taskId, id, { score: null, comment: '本页评语', expectedVersion: 1 });
    expect(f.comment.value).toBe('本页评语');
    expect(f.conflict.value).toMatchObject({ version: 2, score: 2, comment: '另一页正式评语' });
    expect(db.answer(id).gradingDraft).toBeNull();
  });

  it('已经发送却丢失回执的草稿，重新核验后仍只等核对', async () => {
    const f = await ready(), id = f.current.value!.answerId;
    ctx.api.draft.mockImplementationOnce(async (_task: string, answerId: string, input: GradeInput) => {
      db.mutate('draft', answerId, input);
      throw new LiveApiError(503, 'DEPENDENCY_UNAVAILABLE', '回执丢失');
    });
    f.edit('comment', '服务器已经保存');
    await vi.advanceTimersByTimeAsync(1000);
    expect(f.unknown.value?.kind).toBe('draft');
    const finish = verification();
    await vi.advanceTimersByTimeAsync(1500);
    finish();
    await vi.advanceTimersByTimeAsync(3000);
    expect(ctx.api.draft).toHaveBeenCalledTimes(1);
    expect(f.unknown.value?.kind).toBe('draft');
    expect(await f.checkUnknown()).toBe(true);
    expect(db.answer(id)).toMatchObject({ version: 2, score: null, gradingDraft: { comment: '服务器已经保存' } });
    expect(ctx.api.draft).toHaveBeenCalledTimes(1);
  });
});

describe('未知结果、版本冲突与失败恢复', () => {
  it('未知A44只A43核对：同版本仍未知，不自动重写；明确放弃用A45栅栏', async () => {
    const f = await ready(), id = f.current.value!.answerId;
    ctx.api.draft.mockRejectedValueOnce(new LiveApiError(0, 'NETWORK_ERROR', 'offline')); f.edit('score', '4'); await f.saveDraft();
    expect(f.unknown.value?.kind).toBe('draft'); expect(await f.checkUnknown()).toBe(false);
    await vi.advanceTimersByTimeAsync(60_000); expect(ctx.api.draft).toHaveBeenCalledTimes(1); expect(f.unknown.value).not.toBeNull();
    expect(f.scoreInput.value).toBe('4'); expect(ctx.api.answer).toHaveBeenCalledWith(db.task.taskId, id, expect.any(AbortSignal));
    await f.discardDraft(); expect(ctx.api.discard).toHaveBeenCalledWith(db.task.taskId, id, 1);
    expect(f.current.value!.version).toBe(2); expect(f.unknown.value).toBeNull(); expect(ctx.api.confirm).not.toHaveBeenCalled();
  });
  it.each(['draft', 'confirm'] as const)('未知%s写实际成功后读A43识别，不再写同一操作', async kind => {
    const f = await ready(); f.edit('score', '0');
    ctx.api[kind].mockImplementationOnce(async (_: string, id: string, input: GradeInput) => { db.mutate(kind, id, input); throw new LiveApiError(503, 'DEPENDENCY_UNAVAILABLE', 'unknown'); });
    if (kind === 'draft') await f.saveDraft(); else await f.confirmGrade();
    expect(f.unknown.value?.kind).toBe(kind); const count = ctx.api[kind].mock.calls.length;
    expect(await f.checkUnknown()).toBe(true); await vi.advanceTimersByTimeAsync(5000);
    expect(f.unknown.value).toBeNull(); expect(ctx.api[kind]).toHaveBeenCalledTimes(count);
    if (kind === 'confirm') { expect(f.current.value!.score).toBe(0); await f.confirmGrade(); expect(ctx.api.confirm).toHaveBeenCalledTimes(1); }
  });
  it('未知A45读取NULL但同版本仍待核对，增版后才确认放弃', async () => {
    const f = await ready(), id = f.current.value!.answerId;
    ctx.api.discard.mockRejectedValueOnce(new LiveApiError(0, 'NETWORK_ERROR', 'offline'));
    await f.discardDraft(); expect(await f.checkUnknown()).toBe(false); expect(f.unknown.value?.kind).toBe('discard');
    db.mutate('discard', id, 1); expect(await f.checkUnknown()).toBe(true); expect(ctx.api.discard).toHaveBeenCalledTimes(1);
  });
  it('未知A45实际成功后再次放弃只读核对，不重复A45或额外增版', async () => {
    const f = await ready(), id = f.current.value!.answerId;
    f.edit('score', '3'); await f.saveDraft();
    ctx.api.discard.mockImplementationOnce(async (_: string, answerId: string, version: number) => { db.mutate('discard', answerId, version); throw new LiveApiError(503, 'DEPENDENCY_UNAVAILABLE', 'unknown'); });
    expect(await f.discardDraft()).toBe(false); expect(f.unknown.value?.kind).toBe('discard'); expect(db.answer(id).version).toBe(3);
    expect(await f.discardDraft()).toBe(true);
    expect(ctx.api.discard).toHaveBeenCalledTimes(1); expect(ctx.api.answer).toHaveBeenCalledWith(db.task.taskId, id, expect.any(AbortSignal));
    expect(f.current.value!.version).toBe(3); expect(db.answer(id).version).toBe(3); expect(f.unknown.value).toBeNull();
    expect(f.hasDraft.value).toBe(false); expect(f.localDirty.value).toBe(false); expect(ctx.api.confirm).not.toHaveBeenCalled();
  });
  it('未知A44同版时A45明确403失败，保留原未知操作与输入锁定，绝不自动重写', async () => {
    const f = await ready(), id = f.current.value!.answerId;
    ctx.api.draft.mockRejectedValueOnce(new LiveApiError(503, 'DEPENDENCY_UNAVAILABLE', 'unknown'));
    f.edit('score', '4'); f.edit('comment', '必须保留的本页输入'); await f.saveDraft();
    const original = clone(f.unknown.value);
    ctx.api.discard.mockRejectedValueOnce(new LiveApiError(403, 'CSRF_INVALID', 'invalid token'));
    expect(await f.discardDraft()).toBe(false);
    expect(ctx.api.discard).toHaveBeenCalledWith(db.task.taskId, id, 1); expect(f.unknown.value).toEqual(original);
    expect(f.current.value!.version).toBe(1); expect(f.scoreInput.value).toBe('4'); expect(f.comment.value).toBe('必须保留的本页输入');
    expect(f.canEdit.value).toBe(false); expect(f.error.value).toContain('原操作仍待核对');
    f.edit('score', '1'); expect(f.scoreInput.value).toBe('4'); expect(await f.saveDraft()).toBe(false); await f.confirmGrade();
    await vi.advanceTimersByTimeAsync(10_000);
    expect(ctx.api.draft).toHaveBeenCalledTimes(1); expect(ctx.api.discard).toHaveBeenCalledTimes(1); expect(ctx.api.confirm).not.toHaveBeenCalled();
    expect(readGradingRecovery(gradingOwner, db.task.taskId, id)!.unknown).toEqual(original);
  });
  it('409保留本地与服务器对照，明确保留本地才用新版本A44，绝不A46', async () => {
    const f = await ready(), id = f.current.value!.answerId;
    db.mutate('draft', id, { score: 1, comment: '另一窗口', expectedVersion: 1 });
    ctx.api.draft.mockRejectedValueOnce(new LiveApiError(409, 'VERSION_CONFLICT', 'conflict'));
    f.edit('score', '4'); f.edit('comment', '本窗口'); await f.saveDraft();
    expect(f.scoreInput.value).toBe('4'); expect(f.comment.value).toBe('本窗口'); expect(f.conflict.value?.gradingDraft?.comment).toBe('另一窗口');
    await vi.advanceTimersByTimeAsync(10_000); expect(ctx.api.draft).toHaveBeenCalledTimes(1);
    await f.keepMine(); expect(ctx.api.draft.mock.calls[1]![2]).toEqual({ score: 4, comment: '本窗口', expectedVersion: 2 });
    expect(f.conflict.value).toBeNull(); expect(f.current.value!.version).toBe(3); expect(ctx.api.confirm).not.toHaveBeenCalled();
  });
  it('409后放弃不能静默采用新版本删除另一窗口草稿，必须先明确采用服务器', async () => {
    const f = await ready(), id = f.current.value!.answerId;
    db.mutate('draft', id, { score: 1, comment: '另一窗口仍需保留', expectedVersion: 1 });
    ctx.api.draft.mockRejectedValueOnce(new LiveApiError(409, 'VERSION_CONFLICT', 'conflict'));
    f.edit('score', '4'); await f.saveDraft();
    expect(await f.discardDraft()).toBe(false); expect(ctx.api.discard).not.toHaveBeenCalled();
    expect(f.conflict.value?.gradingDraft?.comment).toBe('另一窗口仍需保留'); expect(f.scoreInput.value).toBe('4');
    await f.useServer(); expect(f.scoreInput.value).toBe('1'); expect(f.comment.value).toBe('另一窗口仍需保留');
    expect(await f.discardDraft()).toBe(true); expect(ctx.api.discard).toHaveBeenCalledWith(db.task.taskId, id, 2);
    expect(ctx.api.confirm).not.toHaveBeenCalled();
  });
  it('未知A44读出其他更高版本时放弃只建立冲突，不能顺手删除他窗草稿', async () => {
    const f = await ready(), id = f.current.value!.answerId;
    ctx.api.draft.mockRejectedValueOnce(new LiveApiError(0, 'NETWORK_ERROR', 'offline')); f.edit('score', '4'); await f.saveDraft();
    db.mutate('draft', id, { score: 1, comment: '其他窗口', expectedVersion: 1 });
    expect(await f.discardDraft()).toBe(false); expect(ctx.api.discard).not.toHaveBeenCalled();
    expect(f.conflict.value?.version).toBe(2); expect(f.scoreInput.value).toBe('4'); expect(ctx.api.confirm).not.toHaveBeenCalled();
  });
  it('A46已成功而队列刷新失败，重新操作仅重读队列不重复正式确认', async () => {
    const f = await ready(); f.edit('score', '3');
    ctx.api.queue.mockRejectedValueOnce(new LiveApiError(503, 'DEPENDENCY_UNAVAILABLE', 'retry read'));
    await f.confirmGrade(true); expect(ctx.api.confirm).toHaveBeenCalledTimes(1); expect(f.current.value!.score).toBe(3);
    expect(f.queueError.value).toContain('不要重复评分');
    await f.confirmGrade(false); expect(ctx.api.confirm).toHaveBeenCalledTimes(1); expect(ctx.api.draft).toHaveBeenCalledTimes(1);
  });
  it('确认成功后队列失败，手动refresh读回同版，再继续只前进不重复A46', async () => {
    const f = await ready(); f.edit('score', '3');
    ctx.api.queue.mockRejectedValueOnce(new LiveApiError(503, 'DEPENDENCY_UNAVAILABLE', 'retry read'));
    await f.confirmGrade(true); expect(ctx.api.confirm).toHaveBeenCalledTimes(1);
    const version = f.current.value!.version; await f.refresh(); expect(f.current.value!.version).toBe(version);
    await f.confirmGrade(true); await settle(); expect(ctx.api.confirm).toHaveBeenCalledTimes(1);
    expect(f.current.value!.paperItemId).toBe(uuid(12));
  });
  it('未知正式确认经A43核对成功后再刷新，也保留本次确认凭据不重复写', async () => {
    const f = await ready(); f.edit('score', '0');
    ctx.api.confirm.mockImplementationOnce(async (_: string, id: string, input: GradeInput) => { db.mutate('confirm', id, input); throw new LiveApiError(503, 'DEPENDENCY_UNAVAILABLE', 'unknown'); });
    await f.confirmGrade(); expect(await f.checkUnknown()).toBe(true); await f.refresh(); await f.confirmGrade();
    expect(ctx.api.confirm).toHaveBeenCalledTimes(1); expect(f.current.value!.score).toBe(0);
  });
  it('错误ACK不能冒充当前评分成功，保留输入并进入只读核对', async () => {
    const f = await ready(); f.edit('score', '4');
    ctx.api.draft.mockImplementationOnce(async (_: string, id: string, input: GradeInput) => { const result = db.mutate('draft', id, input); result.answer.gradingDraft!.score = 1; return result; });
    expect(await f.saveDraft()).toBe(false); expect(f.localDirty.value).toBe(true); expect(f.scoreInput.value).toBe('4'); expect(f.unknown.value?.kind).toBe('draft');
    expect(ctx.api.confirm).not.toHaveBeenCalled();
  });
});

describe('连续阅卷的位置与身份边界', () => {
  it('after推进仅加载一次新答案，规范化网址不清空已就绪作答，上一份仍回到原答案', async () => {
    const f = await ready({ mode: 'question', paperItemId: uuid(11) });
    const original = f.current.value!.answerId;
    const next = db.answers.find(answer => answer.taskStudentId === uuid(42) && answer.paperItemId === uuid(11))!;
    ctx.api.answer.mockClear();
    f.edit('score', '5'); await f.confirmGrade(true); await settle();
    expect(f.current.value!.answerId).toBe(next.answerId);
    expect(ctx.api.answer.mock.calls.filter((call: string[]) => call[1] === next.answerId)).toHaveLength(1);
    expect(f.history.value.at(-1)?.answerId).toBe(original);
    await f.previous(); await settle();
    expect(f.current.value!.answerId).toBe(original);
    expect(f.current.value!.score).toBe(5);
    expect(ctx.api.confirm).toHaveBeenCalledTimes(1);
  });
  it('侧栏展开收起不重建阅卷状态，不丢未保存分数评语或改变路由', async () => {
    const f = await ready(), sidebar = scope.run(() => useGradingSidebar(ref(true), ref(gradingOwner)))!;
    const current = f.current, id = f.current.value!.answerId; f.edit('score', '4'); f.edit('comment', '正在批阅');
    sidebar.toggle(); await nextTick(); sidebar.toggle(); await nextTick();
    expect(f.current).toBe(current); expect(f.current.value!.answerId).toBe(id); expect(f.localDirty.value).toBe(true);
    expect(f.scoreInput.value).toBe('4'); expect(f.comment.value).toBe('正在批阅'); expect(ctx.router.push).not.toHaveBeenCalled();
    expect(ctx.api.draft).not.toHaveBeenCalled(); expect(ctx.api.confirm).not.toHaveBeenCalled();
  });
  it('advance等待A42时浏览器已切换新题与学生，迟到A42不能拉回旧工作位置', async () => {
    const f = await ready(), oldStudent = f.current.value!.taskStudentId, wait = deferred<ReturnType<GradingFixture['submission']>>();
    ctx.api.submission.mockImplementationOnce(() => wait.promise); const advancing = f.advance();
    const target = db.answers.at(-1)!;
    ctx.route.query = { mode: 'question', reviewStatus: 'pending', pageSize: '20', paperItemId: target.paperItemId, taskStudentId: target.taskStudentId, answerId: target.answerId };
    await settle(); expect(f.current.value!.answerId).toBe(target.answerId);
    wait.resolve(db.submission(oldStudent)); await advancing; await settle();
    expect(f.current.value!.answerId).toBe(target.answerId); expect(f.location.value.answerId).toBe(target.answerId);
    expect(ctx.router.push).not.toHaveBeenCalled();
  });
  it('切换班级与题目后A41失败，旧作答冻结且不得按新网址A44/A46；重读成功才恢复', async () => {
    db.task.classes[0]!.expected = 1;
    db.task.classes.push({ ...db.task.classes[0]!, classId: uuid(31), name: '验证2班' });
    for (const a of db.answers.filter(a => a.taskStudentId === uuid(42))) a.student = { ...a.student, classId: uuid(31), className: '验证2班' };
    const f = await ready(), oldId = f.current.value!.answerId;
    let unavailable = true;
    ctx.api.queue.mockImplementation(async (_: string, filters: QueueFilters) => { if (unavailable && filters.classId === uuid(31)) throw new LiveApiError(503, 'DEPENDENCY_UNAVAILABLE', 'queue unavailable'); return db.queue(filters); });
    await f.changeContext({ mode: 'question', paperItemId: uuid(12), classId: uuid(31) }); await settle();
    expect(f.location.value).toMatchObject({ mode: 'question', paperItemId: uuid(12), classId: uuid(31) });
    expect(f.canEdit.value).toBe(false); f.edit('score', '5'); await f.saveDraft(); await f.confirmGrade();
    expect(ctx.api.draft).not.toHaveBeenCalled(); expect(ctx.api.confirm).not.toHaveBeenCalled();
    unavailable = false; await f.refresh(); await settle();
    expect(f.current.value!.answerId).not.toBe(oldId); expect(f.current.value!.student.classId).toBe(uuid(31));
    expect(f.current.value!.paperItemId).toBe(uuid(12)); expect(f.canEdit.value).toBe(true);
  });
  it('同一工作位置仅刷新队列失败时保留当前已校验作答和编辑能力', async () => {
    const f = await ready(), id = f.current.value!.answerId;
    ctx.api.queue.mockRejectedValueOnce(new LiveApiError(503, 'DEPENDENCY_UNAVAILABLE', 'queue unavailable'));
    await f.refresh(); expect(f.current.value!.answerId).toBe(id); expect(f.canEdit.value).toBe(true);
    f.edit('score', '3'); expect(await f.saveDraft()).toBe(true); expect(ctx.api.draft).toHaveBeenCalledTimes(1);
  });
  it('按学生待阅先去本生下一待阅题，整卷完成后after=taskStudentId', async () => {
    const f = await ready(), studentId = f.current.value!.taskStudentId;
    f.edit('score', '3'); await f.confirmGrade(true); await settle();
    expect(f.current.value!.taskStudentId).toBe(studentId); expect(f.current.value!.paperItemId).toBe(uuid(12));
    expect(ctx.api.queue.mock.calls.some((call: any[]) => call[1].after)).toBe(false);
    f.edit('score', '6'); await f.confirmGrade(true); await settle();
    expect(ctx.api.queue.mock.calls.some((call: any[]) => call[1].after === studentId && call[1].cursor === undefined)).toBe(true);
    expect(f.current.value!.taskStudentId).toBe(uuid(42)); expect(f.current.value!.paperItemId).toBe(uuid(11));
  });
  it('按题连续批阅用after=answerId，保持当前题目', async () => {
    const f = await ready({ mode: 'question', paperItemId: uuid(11) }), id = f.current.value!.answerId;
    f.edit('score', '5'); await f.confirmGrade(true); await settle();
    expect(ctx.api.queue.mock.calls.some((call: any[]) => call[1].after === id && call[1].paperItemId === uuid(11))).toBe(true);
    expect(f.current.value!.taskStudentId).toBe(uuid(42)); expect(f.current.value!.paperItemId).toBe(uuid(11));
  });
  it.each(['all', 'graded'])('%s模式末尾停止，不回队首', async reviewStatus => {
    if (reviewStatus === 'graded') for (const a of db.answers) db.mutate('confirm', a.answerId, { score: 0, comment: '', expectedVersion: 1 });
    const last = db.answers.at(-1)!;
    const f = await ready({ mode: 'question', reviewStatus, paperItemId: uuid(12), answerId: last.answerId, taskStudentId: last.taskStudentId });
    await f.advance(); await settle();
    expect(f.current.value!.answerId).toBe(last.answerId); expect(f.notice.value).toContain('末尾');
    expect(ctx.router.push).not.toHaveBeenCalled();
  });
  it('同人重登恢复本地未保存输入，换人清仓且旧写ACK不能复活', async () => {
    const f = await ready(), id = f.current.value!.answerId; f.edit('score', '4'); f.edit('comment', '会话前输入');
    ctx.session.principalKey = null; ctx.session.user = null; scope.stop(); gradingIdentity(null);
    ctx.session.principalKey = gradingOwner; ctx.session.user = { id: uuid(1), role: 'teacher' }; gradingIdentity(gradingOwner);
    scope = effectScope(); const restored = await ready(); expect(restored.comment.value).toBe('会话前输入');
    const wait = deferred<GradeResult>(); ctx.api.draft.mockImplementationOnce(() => wait.promise); const pending = restored.saveDraft();
    gradingIdentity(`${uuid(2)}:teacher`); ctx.session.principalKey = `${uuid(2)}:teacher`; ctx.session.user = { id: uuid(2), role: 'teacher' };
    wait.resolve(db.mutate('draft', id, { score: 4, comment: '会话前输入', expectedVersion: 1 })); await pending;
    expect(restored.current.value!.version).toBe(1); expect(restored.canEdit.value).toBe(false);
    expect(readGradingRecovery(gradingOwner, db.task.taskId, id)).toBeNull();
  });
});
