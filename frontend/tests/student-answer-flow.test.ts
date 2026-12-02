import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { effectScope, nextTick, reactive, type EffectScope } from 'vue';
import { LiveApiError } from '../src/live/http';
import { clone } from '../src/live/student/model';
import { clearStudentMemory, readRecovery, studentIdentity } from '../src/live/student/memory';
import { draft, receipt, sid, studentNow } from './student-support';
import type { UnsubmittedView } from '../src/live/student/types';
const ctx=vi.hoisted(()=>({session:{}as any,api:{}as any,confirm:vi.fn(),leave:null as any}));
vi.mock('vue-router',()=>({onBeforeRouteLeave:(f:any)=>{ctx.leave=f;}}));vi.mock('element-plus',()=>({ElMessageBox:{confirm:ctx.confirm}}));vi.mock('../src/live/session',()=>({useLiveSession:()=>ctx.session}));vi.mock('../src/live/student/api',()=>({useStudentApi:()=>ctx.api}));
import { useStudentAnswers } from '../src/live/student/answer-flow';
let scope:EffectScope,server:UnsubmittedView;
const owner=`${sid(10)}:student`;
async function settle(){for(let i=0;i<8;i++){await Promise.resolve();await nextTick();}}
beforeEach(()=>{vi.useFakeTimers();vi.spyOn(console,'warn').mockImplementation(()=>{});clearStudentMemory();studentIdentity(owner);server=draft();ctx.session=reactive({principalKey:owner,user:{id:sid(10),role:'student'},scopeEpoch:1,checking:false,error:''});ctx.api={get:vi.fn().mockImplementation(async()=>clone(server)),save:vi.fn().mockImplementation(async(_task:string,item:string,value:unknown,version:number)=>{const a=server.answers.find(a=>a.paperItemId===item)!;Object.assign(a,{answerId:sid(30),answerContent:clone(value),version:version+1});return{...clone(a),savedAt:studentNow};}),submit:vi.fn().mockResolvedValue(receipt()),receipt:vi.fn().mockResolvedValue(receipt()),submissionStatus:vi.fn().mockResolvedValue({ receipt: null })};ctx.confirm.mockReset().mockResolvedValue(true);scope=effectScope();});
afterEach(()=>{scope.stop();vi.restoreAllMocks();vi.useRealTimers();});
async function ready(){const f=scope.run(()=>useStudentAnswers(sid(1)))!;await settle();return f;}
function readyWithAnswers() {
  const content = ['已保存的说明', 'A'];
  for (const [index, answer] of server.answers.entries()) {
    Object.assign(answer, { answerId: sid(30 + index), answerContent: content[index]!, version: 1 });
  }
  server.savedAt = studentNow;
  return ready();
}
function expireAndLeave() {
  ctx.session.principalKey=null;
  ctx.session.user=null;
  ctx.session.scopeEpoch++;
  studentIdentity(null);
  scope.stop();
}
function signInAgain() {
  ctx.session.principalKey=owner;
  ctx.session.user={id:sid(10),role:'student'};
  ctx.session.scopeEpoch++;
  studentIdentity(owner);
  scope=effectScope();
}
describe('逐题串行保存与提交',()=>{
 it('停顿1秒后才保存，旧ACK不把后来输入误标为已保存，同题不重叠',async()=>{const f=await ready();let resolve!:(v:any)=>void;ctx.api.save.mockImplementationOnce(()=>new Promise(r=>{resolve=r;}));f.update(sid(3),'第一版');await vi.advanceTimersByTimeAsync(1000);expect(ctx.api.save).toHaveBeenCalledTimes(1);f.update(sid(3),'第二版');expect(f.entries[sid(3)]!.unknown).toBe(true);resolve({paperItemId:sid(3),answerId:sid(30),answerContent:'第一版',version:1,savedAt:studentNow});await settle();expect(ctx.api.save).toHaveBeenCalledTimes(2);expect(ctx.api.save.mock.calls[1]!.slice(2)).toEqual(['第二版',1]);expect(f.entries[sid(3)]!.value).toBe('第二版');expect(f.dirty.value).toBe(false);});
 it('跨题也走同一写队列；提交只发覆盖整卷的确认版本，不发旧整卷答案',async()=>{const f=await ready();f.update(sid(3),'说明');f.update(sid(4),'A');await Promise.all([f.flush(),f.flush()]);expect(ctx.api.save.mock.calls.map((c:any)=>c[1])).toEqual([sid(3),sid(4)]);await f.submit();expect(ctx.api.submit).toHaveBeenCalledWith(sid(1),[{paperItemId:sid(3),version:1},{paperItemId:sid(4),version:1}]);expect(f.receipt.value).toEqual(receipt());expect(f.view.value?.answerStatus).toBe('submitted');expect(f.questions.value).toEqual([]);});
 it('答卷有空题时停止主动提交，答齐后仍须确认保存成功', async () => {
  const f = await ready();
  f.update(sid(3), '本页保留');
  expect(f.allAnswered.value).toBe(false);
  await f.submit();
  expect(ctx.api.submit).not.toHaveBeenCalled();

  f.update(sid(4), 'A');
  expect(f.allAnswered.value).toBe(true);
  ctx.api.save.mockRejectedValueOnce(new LiveApiError(422, 'VALIDATION_ERROR', '内容错误'));
  await f.submit();
  expect(ctx.api.submit).not.toHaveBeenCalled();
  expect(f.entries[sid(3)]!.value).toBe('本页保留');
  expect(f.dirty.value).toBe(true);

  await f.retrySave(sid(3));
  await f.submit();
  expect(ctx.api.submit).toHaveBeenCalledWith(sid(1), [
    { paperItemId: sid(3), version: 1 },
    { paperItemId: sid(4), version: 1 },
  ]);
 });
 it('提交前冻结输入且双点只发一次，原始逐题版本完整保留',async()=>{const f=await ready();f.update(sid(3),'原答案');f.update(sid(4),'A');let resolve!:(v:any)=>void;ctx.api.save.mockImplementationOnce(()=>new Promise(r=>{resolve=r;}));const first=f.submit(),second=f.submit();expect(f.readOnly.value).toBe(true);f.update(sid(3),'不允许的新输入');expect(f.entries[sid(3)]!.value).toBe('原答案');await settle();resolve({paperItemId:sid(3),answerId:sid(30),answerContent:'原答案',version:1,savedAt:studentNow});await Promise.all([first,second]);expect(ctx.api.submit).toHaveBeenCalledTimes(1);});
 it('保存503未知后只读核对，已保存内容匹配时不重复写',async()=>{const f=await ready();ctx.api.save.mockImplementationOnce(async()=>{Object.assign(server.answers[0]!,{answerId:sid(30),version:1,answerContent:'已实际提交'});throw new LiveApiError(503,'DEPENDENCY_UNAVAILABLE','unknown');});f.update(sid(3),'已实际提交');await f.flush();expect(f.entries[sid(3)]!.unknown).toBe(true);await f.load();expect(f.dirty.value).toBe(false);expect(f.entries[sid(3)]!.unknown).toBe(false);expect(ctx.api.save).toHaveBeenCalledTimes(1);});
 it('保存回执不能用错误答案冒充当前输入已保存',async()=>{const f=await ready();ctx.api.save.mockResolvedValueOnce({paperItemId:sid(3),answerId:sid(30),answerContent:'别的答案',version:1,savedAt:studentNow});f.update(sid(3),'本页输入');await f.flush();expect(f.entries[sid(3)]!.value).toBe('本页输入');expect(f.dirty.value).toBe(true);expect(f.entries[sid(3)]!.unknown).toBe(true);});
 it('服务器仍旧版本不证明未知写失败，不自动重发；主动重试仍用原版本',async()=>{const f=await ready();ctx.api.save.mockRejectedValueOnce(new LiveApiError(0,'NETWORK_ERROR','offline'));f.update(sid(3),'离线答案');await f.flush();await f.load();await vi.advanceTimersByTimeAsync(10_000);expect(ctx.api.save).toHaveBeenCalledTimes(1);expect(f.entries[sid(3)]!.unknown).toBe(true);await f.retrySave(sid(3));expect(ctx.api.save.mock.calls[1]!.slice(2)).toEqual(['离线答案',0]);});
 it('同题多标签409保留本地与服务器答案，明确确认才用新版本保存',async()=>{const f=await ready();Object.assign(server.answers[0]!,{answerId:sid(30),version:1,answerContent:'另一窗口'});ctx.api.save.mockRejectedValueOnce(new LiveApiError(409,'VERSION_CONFLICT','conflict'));f.update(sid(3),'本窗口');await f.flush();expect(f.entries[sid(3)]!.value).toBe('本窗口');expect(f.entries[sid(3)]!.conflict?.answerContent).toBe('另一窗口');await f.resolveConflict(sid(3),'mine');expect(ctx.api.save.mock.calls[1]!.slice(2)).toEqual(['本窗口',1]);});
 it('原交卷503后先读回执，CSRF重试失败仍保留冻结版本',async()=>{
  const f=await readyWithAnswers();ctx.api.submit.mockRejectedValueOnce(new LiveApiError(503,'DEPENDENCY_UNAVAILABLE','unknown'));
  await f.submit();
  const original=clone(f.pendingSubmit.value);
  ctx.api.receipt.mockRejectedValueOnce(new LiveApiError(409,'NOT_SUBMITTED','尚未提交'));
  ctx.api.submit.mockRejectedValueOnce(new LiveApiError(403,'CSRF_INVALID','expired'));
  await f.retrySubmit();
  expect(ctx.api.submit).toHaveBeenCalledTimes(2);
  expect(ctx.api.receipt.mock.invocationCallOrder[0]).toBeLessThan(ctx.api.submit.mock.invocationCallOrder[1]);
  expect(f.pendingSubmit.value).toEqual(original);expect(f.receipt.value).toBeNull();
  await f.checkResult();
  expect(f.receipt.value).toEqual(receipt());
 });
 it('已确认交卷不能被迟到旧A50重开',async()=>{const f=await readyWithAnswers();let resolve!:(v:any)=>void;ctx.api.get.mockImplementationOnce(()=>new Promise(r=>{resolve=r;}));const read=f.load();await f.submit();resolve(draft());await read;expect(f.view.value?.answerStatus).toBe('submitted');expect(f.questions.value).toEqual([]);});
 it('三个并发flush等待旧请求后仍只有一个写入者',async()=>{const f=await ready();let resolve!:(v:any)=>void;ctx.api.save.mockImplementationOnce(()=>new Promise(r=>{resolve=r;}));f.update(sid(3),'第一题');const first=f.flush();f.update(sid(4),'A');const second=f.flush(),third=f.flush();await settle();expect(ctx.api.save).toHaveBeenCalledTimes(1);resolve({paperItemId:sid(3),answerId:sid(30),answerContent:'第一题',version:1,savedAt:studentNow});await Promise.all([first,second,third]);expect(ctx.api.save.mock.calls.map((c:any)=>c[1])).toEqual([sid(3),sid(4)]);});
 it('离开必须三选，取消不写；保存后离开仅保存答案不交卷',async()=>{const f=await ready();f.update(sid(3),'待决定');const cancelled=f.allowLeave();expect(f.decision.visible.value).toBe(true);expect(ctx.api.save).not.toHaveBeenCalled();f.decision.settle('cancel');expect(await cancelled).toBe(false);const save=f.allowLeave();f.decision.settle('save');expect(await save).toBe(true);expect(ctx.api.save).toHaveBeenCalledTimes(1);expect(ctx.api.submit).not.toHaveBeenCalled();});
 it('放弃本地答案离开仍保留未知交卷清单，重进不能解锁编辑',async()=>{const f=await readyWithAnswers();ctx.api.submit.mockRejectedValueOnce(new LiveApiError(503,'DEPENDENCY_UNAVAILABLE','unknown'));await f.submit();const versions=clone(f.pendingSubmit.value);const leave=f.allowLeave();f.decision.settle('discard');expect(await leave).toBe(true);scope.stop();scope=effectScope();const restored=await ready();expect(restored.pendingSubmit.value).toEqual(versions);expect(restored.readOnly.value).toBe(true);expect(ctx.api.submit).toHaveBeenCalledTimes(1);});
});
describe('时间、恢复和身份边界',()=>{
 it('自然到期仅有限1/2/5秒查询，绝不POST强制提交或补写本页答案',async()=>{Object.assign(server,{effectiveDeadlineAt:'2026-11-12T00:00:00Z',readOnly:true,canSave:false,canSubmit:false,autoSubmitPending:true});const f=await ready();await vi.advanceTimersByTimeAsync(1000);await vi.advanceTimersByTimeAsync(2000);await vi.advanceTimersByTimeAsync(5000);await vi.advanceTimersByTimeAsync(60_000);expect(ctx.api.get).toHaveBeenCalledTimes(4);expect(ctx.api.submissionStatus).not.toHaveBeenCalled();expect(ctx.api.save).not.toHaveBeenCalled();expect(ctx.api.submit).not.toHaveBeenCalled();expect(f.readOnly.value).toBe(true);});
 it('历史已关闭草稿保留本页未保存输入，不显示提交成功',async()=>{const f=await ready();f.update(sid(3),'未保存');Object.assign(server,{taskStatus:'closed',availability:'closed',readOnly:true,canSave:false,canSubmit:false});await f.load();expect(f.entries[sid(3)]!.value).toBe('未保存');await f.flush();expect(ctx.api.save).not.toHaveBeenCalled();expect(f.receipt.value).toBeNull();});
 it('主动核对到教师收卷的正式回执才标为提交，并取消尚未发送的自动保存', async () => {
  const f = await ready();
  const collected = { ...receipt(), submissionSource: 'teacher_close' };
  await vi.advanceTimersByTimeAsync(2000);
  expect(ctx.api.submissionStatus).toHaveBeenCalledTimes(1);
  expect(f.receipt.value).toBeNull();
  await vi.advanceTimersByTimeAsync(1900);
  f.update(sid(3), '尚未提交到服务器');
  ctx.api.submissionStatus.mockResolvedValueOnce({ receipt: collected });
  await vi.advanceTimersByTimeAsync(100);
  expect(f.receipt.value).toEqual(collected);
  expect(f.view.value?.answerStatus).toBe('submitted');
  expect(f.questions.value).toEqual([]);
  expect(await f.allowLeave()).toBe(true);
  await vi.advanceTimersByTimeAsync(10_000);
  expect(ctx.api.submissionStatus).toHaveBeenCalledTimes(2);
  expect(ctx.api.save).not.toHaveBeenCalled();
  expect(ctx.api.submit).not.toHaveBeenCalled();
 });
 it('收卷回执确认后忽略保存迟到失败并允许退出等待中的答题页', async () => {
  const f = await ready();
  let rejectSave!: (failure: unknown) => void;
  ctx.api.save.mockImplementationOnce(() => new Promise((_resolve, reject) => { rejectSave = reject; }));
  f.update(sid(3), '仍在保存');
  const saving = f.flush();
  const leaving = f.allowLeave();
  ctx.api.submissionStatus.mockResolvedValueOnce({ receipt: { ...receipt(), submissionSource: 'teacher_close' } });
  await vi.advanceTimersByTimeAsync(2000);
  expect(f.receipt.value?.submissionSource).toBe('teacher_close');
  rejectSave(new LiveApiError(409, 'TASK_CLOSED', '已结束'));
  await saving;
  expect(await leaving).toBe(true);
  expect(f.error.value).toBe('');
  expect(ctx.api.get).toHaveBeenCalledTimes(1);
 });
 it('教师收卷确认后关闭已弹出的离开确认', async () => {
  const f = await ready();
  await vi.advanceTimersByTimeAsync(1900);
  f.update(sid(3), '仍留在当前页面');
  const leaving = f.allowLeave();
  expect(f.decision.visible.value).toBe(true);
  ctx.api.submissionStatus.mockResolvedValueOnce({ receipt: { ...receipt(), submissionSource: 'teacher_close' } });
  await vi.advanceTimersByTimeAsync(100);
  expect(f.decision.visible.value).toBe(false);
  expect(await leaving).toBe(true);
  expect(ctx.api.save).not.toHaveBeenCalled();
 });
 it('后台核对不替代手动提交未知结果的原回执确认', async () => {
  const f = await readyWithAnswers();
  ctx.api.submit.mockRejectedValueOnce(new LiveApiError(503, 'DEPENDENCY_UNAVAILABLE', 'unknown'));
  await f.submit();
  ctx.api.submissionStatus.mockResolvedValueOnce({ receipt: receipt() });
  await vi.advanceTimersByTimeAsync(2000);
  expect(f.pendingSubmit.value).not.toBeNull();
  expect(f.receipt.value).toBeNull();
  expect(f.readOnly.value).toBe(true);
  await f.checkResult();
  expect(f.receipt.value).toEqual(receipt());
  expect(ctx.api.submit).toHaveBeenCalledTimes(1);
 });
 it('离开页面时中止正在核对的请求，迟到的回执不会改变原页面', async () => {
  const f = await ready();
  let complete!: (result: unknown) => void;
  ctx.api.submissionStatus.mockImplementationOnce(() => new Promise(resolve => { complete = resolve; }));
  await vi.advanceTimersByTimeAsync(2000);
  const signal = ctx.api.submissionStatus.mock.calls[0]![1] as AbortSignal;
  expect(signal.aborted).toBe(false);
  scope.stop();
  expect(signal.aborted).toBe(true);
  complete({ receipt: { ...receipt(), submissionSource: 'teacher_close' } });
  await settle();
  expect(f.receipt.value).toBeNull();
  await vi.advanceTimersByTimeAsync(10_000);
  expect(ctx.api.submissionStatus).toHaveBeenCalledTimes(1);
 });
 it('会话失效后同人重登可恢复当前页内存，换人后旧请求不能复活数据',async()=>{const f=await ready();f.update(sid(3),'会话前输入');ctx.session.principalKey=null;ctx.session.user=null;scope.stop();studentIdentity(null);ctx.session.principalKey=owner;ctx.session.user={id:sid(10),role:'student'};studentIdentity(owner);scope=effectScope();const restored=await ready();expect(restored.entries[sid(3)]!.value).toBe('会话前输入');studentIdentity(`${sid(11)}:student`);expect(readRecovery(owner,sid(1))).toBeNull();await restored.flush();expect(ctx.api.save).not.toHaveBeenCalled();});
 it('重登先读服务器，切题或编辑恢复的答案不重发，其他题照常自动保存', async () => {
  const f=await ready();
  f.update(sid(3),'未发出的答题草稿');
  expireAndLeave();
  signInAgain();
  let release!: (value: UnsubmittedView) => void;
  ctx.api.get.mockImplementationOnce(()=>new Promise(resolve=>{release=resolve;}));
  const restored=await ready();
  expect(restored.canSaveRecovered.value).toBe(false);
  expect(restored.entries[sid(3)]).toBeUndefined();
  release(clone(server));
  await settle();
  expect(restored.entries[sid(3)]!.value).toBe('未发出的答题草稿');
  expect(restored.canSaveRecovered.value).toBe(true);
  restored.queueSave(sid(3));
  restored.update(sid(3),'重登后继续编辑的草稿');
  restored.update(sid(4),'A');
  await vi.advanceTimersByTimeAsync(10_000);
  expect(ctx.api.save.mock.calls.map((call: unknown[])=>call[1])).toEqual([sid(4)]);
  await restored.saveRecoveredAnswers();
  expect(ctx.api.save.mock.calls[1]!.slice(1)).toEqual([sid(3),'重登后继续编辑的草稿',0]);
  expect(restored.canSaveRecovered.value).toBe(false);
 });
 it('离开后收到明确的会话拒绝，旧快照中的保存可恢复为待用户保存', async () => {
  const f=await ready();
  let reject!: (reason: unknown) => void;
  ctx.api.save.mockImplementationOnce(()=>new Promise((_resolve, failure)=>{reject=failure;}));
  f.update(sid(3),'旧账号本次被拒绝的答案');
  const saving=f.flush();
  await settle();
  expireAndLeave();
  reject(new LiveApiError(401,'SESSION_EXPIRED','登录已过期'));
  await saving;
  signInAgain();
  const restored=await ready();
  expect(restored.entries[sid(3)]).toMatchObject({unknown:false,saving:false});
  expect(restored.canSaveRecovered.value).toBe(true);
  expect(ctx.api.save).toHaveBeenCalledTimes(1);
  await restored.saveRecoveredAnswers();
  expect(ctx.api.save.mock.calls[1]!.slice(1)).toEqual([sid(3),'旧账号本次被拒绝的答案',0]);
 });
 it('过期时仍无回执的答案保留未知，核对失败不发送原写入', async () => {
  const f=await ready();
  let reject!: (reason: unknown) => void;
  ctx.api.save.mockImplementationOnce(()=>new Promise((_resolve, failure)=>{reject=failure;}));
  f.update(sid(3),'到重登时还无法确认');
  const saving=f.flush();
  await settle();
  expireAndLeave();
  reject(new LiveApiError(0,'NETWORK_ERROR','连接中断'));
  await saving;
  signInAgain();
  const restored=await ready();
  expect(restored.entries[sid(3)]).toMatchObject({unknown:true,saving:false});
  expect(restored.canSaveRecovered.value).toBe(false);
  ctx.api.get.mockRejectedValueOnce(new LiveApiError(503,'DEPENDENCY_UNAVAILABLE','读取失败'));
  expect(await restored.retrySave(sid(3))).toBe(false);
  expect(ctx.api.save).toHaveBeenCalledTimes(1);
 });
 it('重登先读到正式回执时，重试入口不重复交卷',async()=>{
  const f=await readyWithAnswers();
  ctx.api.submit.mockRejectedValueOnce(new LiveApiError(503,'DEPENDENCY_UNAVAILABLE','unknown'));
  await f.submit();
  expireAndLeave();
  signInAgain();
  const restored=await ready();
  await restored.retrySubmit();
  expect(restored.receipt.value).toEqual(receipt());
  expect(ctx.api.submit).toHaveBeenCalledTimes(1);
 });
 it('首次交卷明确被会话拒绝时，重登无需按结果未知冻结答卷',async()=>{
  const f=await readyWithAnswers();
  let reject!: (reason: unknown) => void;
  ctx.api.submit.mockImplementationOnce(()=>new Promise((_resolve, failure)=>{reject=failure;}));
  const submitting=f.submit();
  await settle();
  expect(ctx.api.submit).toHaveBeenCalledTimes(1);
  expireAndLeave();
  reject(new LiveApiError(401,'SESSION_REQUIRED','请先登录'));
  await submitting;
  signInAgain();
  const restored=await ready();
  expect(restored.pendingSubmit.value).toBeNull();
  expect(restored.readOnly.value).toBe(false);
  expect(ctx.api.submit).toHaveBeenCalledTimes(1);
 });
 it('重登后先服从答题时限，服务器已结束时只展示恢复的草稿',async()=>{
  const f=await ready();
  f.update(sid(3),'截止前未发出的输入');
  expireAndLeave();
  Object.assign(server,{taskStatus:'closed',availability:'closed',readOnly:true,canSave:false,canSubmit:false});
  signInAgain();
  const restored=await ready();
  expect(restored.entries[sid(3)]!.value).toBe('截止前未发出的输入');
  expect(restored.readOnly.value).toBe(true);
  expect(restored.canSaveRecovered.value).toBe(false);
  await restored.saveRecoveredAnswers();
  expect(ctx.api.save).not.toHaveBeenCalled();
 });
 it('重登时服务器已有新版本，恢复草稿需先解决冲突',async()=>{
  const f=await ready();
  f.update(sid(3),'原窗口未发出的输入');
  expireAndLeave();
  Object.assign(server.answers[0]!,{answerId:sid(30),version:1,answerContent:'服务器的新答案'});
  signInAgain();
  const restored=await ready();
  expect(restored.entries[sid(3)]!.value).toBe('原窗口未发出的输入');
  expect(restored.entries[sid(3)]!.conflict?.answerContent).toBe('服务器的新答案');
  expect(restored.canSaveRecovered.value).toBe(false);
  await restored.saveRecoveredAnswers();
  expect(ctx.api.save).not.toHaveBeenCalled();
 });
});

describe('切题后的后台保存', () => {
 it('不同题分别等待自己的停顿时间，后题输入不会推迟前题保存', async () => {
  const f = await ready();
  f.update(sid(3), '先写的说明');
  await vi.advanceTimersByTimeAsync(600);
  f.update(sid(4), 'A');
  await vi.advanceTimersByTimeAsync(400);
  expect(ctx.api.save.mock.calls.map((call: unknown[]) => call[1])).toEqual([sid(3)]);
  expect(f.entries[sid(3)]!.savedRevision).toBe(f.entries[sid(3)]!.revision);
  expect(f.entries[sid(4)]!.revision).not.toBe(f.entries[sid(4)]!.savedRevision);
  await vi.advanceTimersByTimeAsync(600);
  expect(ctx.api.save.mock.calls.map((call: unknown[]) => call[1])).toEqual([sid(3), sid(4)]);
  expect(f.dirty.value).toBe(false);
 });

 it('切题立即排队但不冻结下一题输入，慢请求期间仍只有一个写入者', async () => {
  const f = await ready();
  let resolve!: (value: unknown) => void;
  ctx.api.save.mockImplementationOnce(() => new Promise(result => { resolve = result; }));
  f.update(sid(3), '前题仍在保存');
  f.queueSave(sid(3));
  await settle();
  expect(ctx.api.save).toHaveBeenCalledTimes(1);
  expect(f.readOnly.value).toBe(false);
  f.update(sid(4), 'A');
  f.queueSave(sid(4));
  await settle();
  expect(f.entries[sid(4)]!.value).toBe('A');
  expect(ctx.api.save).toHaveBeenCalledTimes(1);
  resolve({ paperItemId: sid(3), answerId: sid(30), answerContent: '前题仍在保存', version: 1, savedAt: studentNow });
  await settle();
  expect(ctx.api.save.mock.calls.map((call: unknown[]) => call[1])).toEqual([sid(3), sid(4)]);
  expect(f.dirty.value).toBe(false);
 });

 it('一题明确保存失败不堵住后题，交卷仍等待全部成功', async () => {
  const f = await ready();
  ctx.api.save.mockRejectedValueOnce(new LiveApiError(422, 'VALIDATION_ERROR', '第一题需要核对'));
  f.update(sid(3), '保留的输入');
  f.queueSave(sid(3));
  await settle();
  expect(f.entries[sid(3)]!.error).toBeTruthy();
  f.update(sid(4), 'A');
  f.queueSave(sid(4));
  await settle();
  expect(ctx.api.save.mock.calls.map((call: unknown[]) => call[1])).toEqual([sid(3), sid(4)]);
  expect(f.entries[sid(4)]!.savedRevision).toBe(f.entries[sid(4)]!.revision);
  expect(f.entries[sid(3)]!.value).toBe('保留的输入');
  await vi.advanceTimersByTimeAsync(5000);
  expect(ctx.api.save).toHaveBeenCalledTimes(2);
  await f.submit();
  expect(ctx.api.submit).not.toHaveBeenCalled();
  expect(f.entries[sid(3)]!.value).toBe('保留的输入');
  await f.retrySave(sid(3));
  await f.submit();
  expect(ctx.api.submit).toHaveBeenCalledTimes(1);
 });

 it('一题写结果未知仍可保存其他题，切回未知题不会自动重发', async () => {
  const f = await ready();
  ctx.api.save.mockRejectedValueOnce(new LiveApiError(0, 'NETWORK_ERROR', '结果未知'));
  f.update(sid(3), '待确认的答案');
  f.queueSave(sid(3));
  await settle();
  f.update(sid(4), 'A');
  f.queueSave(sid(4));
  await settle();
  f.queueSave(sid(3));
  await vi.advanceTimersByTimeAsync(10_000);
  expect(ctx.api.save.mock.calls.map((call: unknown[]) => call[1])).toEqual([sid(3), sid(4)]);
  expect(f.entries[sid(3)]!.unknown).toBe(true);
  expect(f.entries[sid(3)]!.value).toBe('待确认的答案');
  expect(f.entries[sid(4)]!.savedRevision).toBe(f.entries[sid(4)]!.revision);
  await f.submit();
  expect(ctx.api.submit).not.toHaveBeenCalled();
 });

 it('原题保存返回前已经到期，队列不再发下一题或补交本页答案', async () => {
  const f = await ready();
  let resolve!: (value: unknown) => void;
  ctx.api.save.mockImplementationOnce(() => new Promise(result => { resolve = result; }));
  f.update(sid(3), '截止前已发出的答案');
  f.queueSave(sid(3));
  await settle();
  f.update(sid(4), 'A');
  f.queueSave(sid(4));
  Object.assign(server, { effectiveDeadlineAt: studentNow, serverNow: '2026-11-12T01:00:01.123456Z', readOnly: true, canSave: false, canSubmit: false, autoSubmitPending: true });
  await f.load();
  expect(f.readOnly.value).toBe(true);
  resolve({ paperItemId: sid(3), answerId: sid(30), answerContent: '截止前已发出的答案', version: 1, savedAt: studentNow });
  await settle();
  await vi.advanceTimersByTimeAsync(10_000);
  expect(ctx.api.save).toHaveBeenCalledTimes(1);
  expect(f.entries[sid(4)]!.value).toBe('A');
  expect(f.entries[sid(4)]!.revision).not.toBe(f.entries[sid(4)]!.savedRevision);
  expect(ctx.api.submit).not.toHaveBeenCalled();
 });

 it('换身份后旧请求不能推进版本或继续发送已经排队的后题', async () => {
  const f = await ready();
  let resolve!: (value: unknown) => void;
  ctx.api.save.mockImplementationOnce(() => new Promise(result => { resolve = result; }));
  f.update(sid(3), '甲学生答案');
  f.queueSave(sid(3));
  await settle();
  f.update(sid(4), 'A');
  f.queueSave(sid(4));
  ctx.session.principalKey = `${sid(11)}:student`;
  ctx.session.user = { id: sid(11), role: 'student' };
  studentIdentity(ctx.session.principalKey);
  resolve({ paperItemId: sid(3), answerId: sid(30), answerContent: '甲学生答案', version: 1, savedAt: studentNow });
  await settle();
  await vi.advanceTimersByTimeAsync(10_000);
  expect(ctx.api.save).toHaveBeenCalledTimes(1);
  expect(f.entries[sid(3)]!.version).toBe(0);
  expect(f.entries[sid(4)]!.version).toBe(0);
  expect(readRecovery(owner, sid(1))).toBeNull();
 });

 it('读回并明确采用较新服务器答案后，迟到保存回执不能把版本退回', async () => {
  const f = await ready();
  let resolve!: (value: unknown) => void;
  ctx.api.save.mockImplementationOnce(() => new Promise(result => { resolve = result; }));
  f.update(sid(3), '先发出的本页答案');
  f.queueSave(sid(3));
  await settle();
  Object.assign(server.answers[0]!, { answerId: sid(30), answerContent: '明确采用的服务器新答案', version: 2 });
  await f.load();
  expect(f.entries[sid(3)]!.conflict?.version).toBe(2);
  await f.resolveConflict(sid(3), 'server');
  expect(f.entries[sid(3)]!.version).toBe(2);
  resolve({ paperItemId: sid(3), answerId: sid(30), answerContent: '先发出的本页答案', version: 1, savedAt: studentNow });
  await settle();
  expect(f.entries[sid(3)]!.version).toBe(2);
  expect(f.entries[sid(3)]!.value).toBe('明确采用的服务器新答案');
  expect(f.entries[sid(3)]!.saved).toBe('明确采用的服务器新答案');
  expect(ctx.api.save).toHaveBeenCalledTimes(1);
 });

 it('保存已确认后，较早发出的读取不能抹掉答案或回退版本', async () => {
  const f = await ready();
  let resolveRead!: (value: unknown) => void;
  const stale = clone(server);
  ctx.api.get.mockImplementationOnce(() => new Promise(result => { resolveRead = result; }));
  const reading = f.load();
  f.update(sid(3), '已经确认的答案');
  await f.flush(sid(3));
  expect(f.entries[sid(3)]!.version).toBe(1);
  resolveRead(stale);
  await reading;
  expect(f.entries[sid(3)]!.value).toBe('已经确认的答案');
  expect(f.entries[sid(3)]!.saved).toBe('已经确认的答案');
  expect(f.entries[sid(3)]!.version).toBe(1);
  expect(f.dirty.value).toBe(false);
 });

 it('离开整份试卷先等待在途保存，保存成功后离开不会额外交卷', async () => {
  const f = await ready();
  let resolve!: (value: unknown) => void;
  ctx.api.save.mockImplementationOnce(() => new Promise(result => { resolve = result; }));
  f.update(sid(3), '离开前仍在保存');
  f.queueSave(sid(3));
  await settle();
  const leave = f.allowLeave();
  expect(f.decision.visible.value).toBe(false);
  resolve({ paperItemId: sid(3), answerId: sid(30), answerContent: '离开前仍在保存', version: 1, savedAt: studentNow });
  expect(await leave).toBe(true);
  expect(ctx.api.submit).not.toHaveBeenCalled();
 });

 it('读取已证明旧保存成功后，迟到503不会重新标错或挡住本题新修订', async () => {
  const f = await ready();
  let reject!: (reason: unknown) => void;
  ctx.api.save.mockImplementationOnce(() => new Promise((_result, failure) => { reject = failure; }));
  f.update(sid(3), '服务器已经保存的第一版');
  f.queueSave(sid(3));
  await settle();
  Object.assign(server.answers[0]!, { answerId: sid(30), answerContent: '服务器已经保存的第一版', version: 1 });
  await f.load();
  expect(f.entries[sid(3)]!.unknown).toBe(false);
  expect(f.entries[sid(3)]!.savedRevision).toBe(f.entries[sid(3)]!.revision);
  f.update(sid(3), '此后继续填写的第二版');
  f.queueSave(sid(3));
  expect(ctx.api.save).toHaveBeenCalledTimes(1);
  reject(new LiveApiError(503, 'DEPENDENCY_UNAVAILABLE', '旧请求回执丢失'));
  await settle();
  expect(ctx.api.save).toHaveBeenCalledTimes(2);
  expect(ctx.api.save.mock.calls[1]!.slice(2)).toEqual(['此后继续填写的第二版', 1]);
  expect(f.entries[sid(3)]!.version).toBe(2);
  expect(f.entries[sid(3)]!.error).toBe('');
  expect(f.entries[sid(3)]!.unknown).toBe(false);
  expect(f.dirty.value).toBe(false);
 });

 it('离页等待与三选期间立即冻结输入，取消恢复编辑且保存后离开仍可写入', async () => {
  const f = await ready();
  let resolve!: (value: unknown) => void;
  ctx.api.save.mockImplementationOnce(() => new Promise(result => { resolve = result; }));
  f.update(sid(3), '等待中的第一题');
  f.queueSave(sid(3));
  await settle();
  f.update(sid(4), 'A');
  const leaving = f.allowLeave();
  expect(f.readOnly.value).toBe(true);
  expect(f.decision.visible.value).toBe(false);
  f.update(sid(4), 'B');
  expect(f.entries[sid(4)]!.value).toBe('A');
  resolve({ paperItemId: sid(3), answerId: sid(30), answerContent: '等待中的第一题', version: 1, savedAt: studentNow });
  await settle();
  expect(f.decision.visible.value).toBe(true);
  expect(f.readOnly.value).toBe(true);
  f.decision.settle('cancel');
  expect(await leaving).toBe(false);
  expect(f.readOnly.value).toBe(false);
  f.update(sid(4), 'B');
  expect(f.entries[sid(4)]!.value).toBe('B');
  const savingLeave = f.allowLeave();
  expect(f.readOnly.value).toBe(true);
  f.decision.settle('save');
  expect(await savingLeave).toBe(true);
  expect(ctx.api.save.mock.calls.map((call: unknown[]) => call[1])).toEqual([sid(3), sid(4)]);
  expect(f.entries[sid(4)]!.saved).toBe('B');
  expect(ctx.api.submit).not.toHaveBeenCalled();
 });
});
