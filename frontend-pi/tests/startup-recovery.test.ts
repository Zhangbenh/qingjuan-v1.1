import { describe,expect,it } from 'vitest';
import { autoResumeTask,StartupRecoveryGate } from '../src/domain/startup-recovery';
import { clone } from '../src/domain/model';
import { draft,id,now,owner,recovery } from './fixtures';
describe('冷启动单次恢复判定',()=>{
 it('唯一有效本人draft可恢复原题号',()=>{const r=recovery(),v=draft();expect(autoResumeTask(owner,[r],new Map([[r.taskId,v]]))).toBe(id(1));expect(r.lastQuestionId).toBe(id(7));});
 it('多份、不同owner、不同分配、未知保存和未知交卷不自动进入',()=>{const r=recovery(),v=draft(),map=new Map([[r.taskId,v]]);expect(autoResumeTask(owner,[r,clone(r)],map)).toBeNull();expect(autoResumeTask('another',[r],map)).toBeNull();expect(autoResumeTask(owner,[{...r,taskStudentId:id(99)}],map)).toBeNull();r.entries[id(7)]!.sentUnknown=true;r.entries[id(7)]!.sent={value:'离线草稿',baseVersion:0,localRevision:1};expect(autoResumeTask(owner,[r],map)).toBeNull();r.entries[id(7)]!.sentUnknown=false;r.pendingSubmit=v.questions.map(q=>({paperItemId:q.paperItemId,version:0}));expect(autoResumeTask(owner,[r],map)).toBeNull();});
 it('未到deadline、允许保存和服务端active缺一不可',()=>{const r=recovery(),v=draft();v.effectiveDeadlineAt=now;expect(autoResumeTask(owner,[r],new Map([[r.taskId,v]]))).toBeNull();v.effectiveDeadlineAt=null;v.readOnly=true;v.canSave=false;v.canSubmit=false;expect(autoResumeTask(owner,[r],new Map([[r.taskId,v]]))).toBeNull();});
 it('依据fresh服务器答案重判冲突，不依赖已清空的持久conflict',()=>{const r=recovery(),v=draft();Object.assign(v.answers[4]!,{answerId:id(40),version:1,answerContent:'另一设备答案'});expect(r.entries[id(7)]!.conflict).toBeNull();expect(autoResumeTask(owner,[r],new Map([[r.taskId,v]]))).toBeNull();v.answers[4]!.answerContent='离线草稿';expect(autoResumeTask(owner,[r],new Map([[r.taskId,v]]))).toBe(id(1));});
 it('首次任务页只claim一次，手动返回不再自动跳',()=>{const g=new StartupRecoveryGate();g.observeAuthenticatedRoute('/login');expect(g.claim()).toBe(true);expect(g.claim()).toBe(false);});
 it('冷启动已在作答或说明页，之后返回任务页不再触发',()=>{const g=new StartupRecoveryGate();g.observeAuthenticatedRoute(`/tasks/${id(1)}/answer`);expect(g.claim()).toBe(false);});
});
