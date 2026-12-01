import 'fake-indexeddb/auto';
import { afterEach,beforeEach,describe,expect,it,vi } from 'vitest';
import { AnswerController,answerState } from '../src/domain/answer-controller';
import { IndexedDrafts } from '../src/platform/drafts';
import { ApiError } from '../src/services/api';
import { clone, formatSubmissionSource } from '../src/domain/model';
import { draft,id,owner,receipt,recovery,now } from './fixtures';
let server=draft(),online=true,identity=true,s:IndexedDrafts,api:any,c:AnswerController;
beforeEach(()=>{vi.useFakeTimers({toFake:["setTimeout","clearTimeout","Date"]});server=draft();online=true;identity=true;s=new IndexedDrafts(`test-${crypto.randomUUID()}`);api={get:vi.fn(async()=>clone(server)),save:vi.fn(async(_task:string,item:string,value:any,version:number)=>{const a=server.answers.find(a=>a.paperItemId===item)!;if(a.version!==version)throw new ApiError(409,'VERSION_CONFLICT','冲突');Object.assign(a,{answerId:id(40),answerContent:clone(value),version:version+1});return{...clone(a),savedAt:now};}),submit:vi.fn(async()=>receipt()),receipt:vi.fn(async()=>{throw new ApiError(409,'NOT_SUBMITTED','未交');})};});
afterEach(async()=>{await c?.dispose();await s.close();vi.restoreAllMocks();vi.useRealTimers();});
async function ready(){c=new AnswerController(answerState(),{api,drafts:s,lease:{acquire:async()=>true,release(){}},owner,taskId:id(1),networkReady:()=>online,identityValid:()=>identity});await c.init();return c;}
describe('离线作答和安全恢复',()=>{
 it('跨过截止后只校准一次，不形成每秒轮询或补存',async()=>{let mono=0;vi.spyOn(performance,'now').mockImplementation(()=>mono);server.effectiveDeadlineAt=new Date(Date.parse(now)+1000).toISOString();await ready();Object.assign(server,{availability:'expired',readOnly:true,canSave:false,canSubmit:false});mono=2000;c.tick();await vi.waitFor(()=>expect(api.get).toHaveBeenCalledTimes(2));await vi.advanceTimersByTimeAsync(100);mono=4000;c.tick();mono=5000;c.tick();expect(api.get).toHaveBeenCalledTimes(2);expect(api.save).not.toHaveBeenCalled();});
 it('云端已保存时也保留上次题号，重启恢复原题',async()=>{await ready();c.selectQuestion(id(7));await c.persist();await c.dispose();await ready();expect(c.state.lastQuestionId).toBe(id(7));expect(api.save).not.toHaveBeenCalled();});
 it('确定未发出的离线草稿重启后按原版本自动补存',async()=>{await ready();online=false;c.update(id(7),'离线答案');await c.persist();await c.dispose();expect(api.save).not.toHaveBeenCalled();online=true;await ready();expect(api.save).toHaveBeenCalledTimes(1);expect(api.save.mock.calls[0].slice(2)).toEqual(['离线答案',0]);expect(c.dirty).toBe(false);});
 it('先落盘sentUnknown，再发请求；旧ACK保留更新输入',async()=>{await ready();let resolve!:(v:any)=>void;api.save.mockImplementationOnce(async()=>{const r=await s.read(owner,id(1),id(2));expect(r?.entries[id(7)]?.sentUnknown).toBe(true);return new Promise(r=>{resolve=r;});});c.update(id(7),'第一版');const save=c.flush();await vi.waitFor(()=>expect(resolve).toBeTypeOf('function'));c.update(id(7),'第二版');resolve({paperItemId:id(7),answerId:id(40),answerContent:'第一版',version:1,savedAt:now});await save;expect(api.save).toHaveBeenCalledTimes(2);expect(c.state.entries[id(7)]!.value).toBe('第二版');});
 it('响应丢失但服务器已保存，重启读回确认且不重复写',async()=>{await ready();api.save.mockImplementationOnce(async(_t:string,item:string,value:any)=>{Object.assign(server.answers.find(a=>a.paperItemId===item)!,{answerId:id(40),answerContent:value,version:1});throw new ApiError(0,'NETWORK_ERROR','offline');});c.update(id(7),'实际已保存');await c.flush();expect(c.state.entries[id(7)]!.sentUnknown).toBe(true);await c.dispose();await ready();expect(c.dirty).toBe(false);expect(api.save).toHaveBeenCalledTimes(1);});
 it('未知保存服务器仍原版本不自动重发；主动重试原快照',async()=>{await ready();api.save.mockRejectedValueOnce(new ApiError(503,'DEPENDENCY_UNAVAILABLE','unknown'));c.update(id(7),'原发送');await c.flush();c.update(id(7),'更新输入');await c.load();expect(api.save).toHaveBeenCalledTimes(1);await c.retrySave(id(7));expect(api.save.mock.calls[1].slice(2)).toEqual(['原发送',0]);expect(c.state.entries[id(7)]!.value).toBe('更新输入');expect(c.dirty).toBe(true);});
 it('另一设备改变答案，明确选择后才覆盖',async()=>{await s.write(recovery(),0);Object.assign(server.answers[4]!,{answerId:id(40),version:1,answerContent:'另一设备'});await ready();expect(c.state.entries[id(7)]!.conflict?.answerContent).toBe('另一设备');expect(api.save).not.toHaveBeenCalled();await c.resolveConflict(id(7),'mine');expect(api.save.mock.calls[0].slice(2)).toEqual(['离线草稿',1]);});
 it('未知交卷先持久化原版本，重启后锁定且只查回执',async()=>{await ready();api.submit.mockImplementationOnce(async()=>{expect((await s.read(owner,id(1),id(2)))?.pendingSubmit).toHaveLength(5);throw new ApiError(503,'DEPENDENCY_UNAVAILABLE','unknown');});await c.submit();const versions=clone(c.state.pendingSubmit);await c.dispose();await ready();expect(c.canEdit).toBe(false);expect(c.state.pendingSubmit).toEqual(versions);expect(api.submit).toHaveBeenCalledTimes(1);api.submit.mockResolvedValueOnce(receipt());await c.retrySubmit();expect(api.submit.mock.calls[1][1]).toEqual(versions);expect(c.state.receipt).toEqual(receipt());expect(await s.list(owner)).toEqual([]);});
 it('未知交卷查到回执即删除本机草稿，不重新开放',async()=>{const r=recovery();r.pendingSubmit=server.questions.map(q=>({paperItemId:q.paperItemId,version:0}));await s.write(r,0);api.receipt.mockResolvedValueOnce(receipt());await ready();expect(c.state.receipt).toEqual(receipt());expect(c.canEdit).toBe(false);expect(api.submit).not.toHaveBeenCalled();});
 it('重新进入已收卷任务时接受教师收卷回执', async () => {
   const submitted = { ...receipt(), submissionSource: 'teacher_close' as const };
   api.get.mockResolvedValueOnce({
     taskId: submitted.taskId, taskStudentId: submitted.taskStudentId, title: submitted.title,
     answerStatus: 'submitted', taskStatus: 'closed', availability: 'closed', serverNow: now,
     readOnly: true, canStart: false, canSave: false, canSubmit: false,
     autoSubmitPending: false, effectiveDeadlineAt: null, receipt: submitted,
   });
   await ready();
   expect(c.state.receipt).toEqual(submitted);
   expect(formatSubmissionSource(submitted.submissionSource)).toBe('教师结束后自动交卷');
   expect(c.canEdit).toBe(false);
   expect(api.save).not.toHaveBeenCalled();
   expect(api.submit).not.toHaveBeenCalled();
 });
 it('到期及关闭后保留本机输入但禁止补存',async()=>{await ready();online=false;c.update(id(7),'迟到输入');await c.persist();Object.assign(server,{taskStatus:'closed',availability:'closed',readOnly:true,canSave:false,canSubmit:false});online=true;await c.load();expect(c.canEdit).toBe(false);expect(c.state.entries[id(7)]!.value).toBe('迟到输入');expect(api.save).not.toHaveBeenCalled();});
 it('本机存储失败时不发送请求、不虚报保护',async()=>{await ready();vi.spyOn(s,'write').mockRejectedValue(new Error('空间不足'));c.update(id(7),'答案');await c.flush();expect(api.save).not.toHaveBeenCalled();expect(c.state.localError).toBe('空间不足');expect(c.state.localSaved).toBe(false);});
 it('清理后旧控制器不能复活草稿或发送',async()=>{await ready();online=false;c.update(id(7),'旧答案');await c.persist();await s.clearOwner(owner);identity=false;online=true;await c.flush();await c.persist();expect(await s.list(owner)).toEqual([]);expect(api.save).not.toHaveBeenCalled();});
 it('分配变更及破损草稿停止恢复，不上传',async()=>{const r=recovery();r.entries[id(7)]!.localRevision=-1;await s.write(r,0);await ready();expect(c.state.error).toContain('数据不完整');expect(api.save).not.toHaveBeenCalled();});
});
