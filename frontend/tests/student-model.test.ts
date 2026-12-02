import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { assertAnswer, assertPage, assertReceipt, assertReceiptResult, assertReceiptReview, assertView, blankAnswer, complete } from '../src/live/student/model';
import { clearStudentMemory, forgetRecovery, memoryGeneration, readRecovery, retainRecovery, studentIdentity } from '../src/live/student/memory';
import { draft, receipt, sid, studentNow, studentPage } from './student-support';
import type { StudentQuestion } from '../src/live/student/types';
const owner=`${sid(10)}:student`;
beforeEach(()=>{clearStudentMemory();studentIdentity(owner);});afterEach(()=>vi.unstubAllGlobals());
describe('真实学生数据边界',()=>{
 it('题面仅接收学生白名单，隐藏教师字段同样拒绝',()=>{const d=draft();expect(()=>assertView(d,d.taskId)).not.toThrow();(d.questions[0] as any).referenceAnswer='不可传给学生';expect(()=>assertView(d,d.taskId)).toThrow();});
 it('开始前个人限时只给摘要，不按questions.length显示为零题',()=>{const d=draft();Object.assign(d,{answerStatus:'not_started',timeLimitMinutes:30,startedAt:null,readOnly:true,canStart:true,canSave:false,canSubmit:false,questions:[],answers:[]});expect(()=>assertView(d,d.taskId)).not.toThrow();expect(d.questionCount).toBe(2);d.questions=draft().questions;expect(()=>assertView(d,d.taskId)).toThrow();});
 it('五题型答案结构、稳定选项和多空完整性分别校验',()=>{const base=draft().questions[0]!;for(const type of ['single','multiple','judge','blank','essay']as const){const q:StudentQuestion={...base,questionType:type,blankCount:type==='blank'?2:0,options:['single','multiple'].includes(type)?draft().questions[1]!.options:[]};const value=blankAnswer(q);expect(()=>assertAnswer({paperItemId:q.paperItemId,answerId:null,version:0,answerContent:value},q)).not.toThrow();expect(complete(q,value)).toBe(false);}const q={...base,questionType:'blank' as const,blankCount:2};expect(complete(q,['水',''])).toBe(false);expect(complete(q,['水','温度'])).toBe(true);expect(()=>assertAnswer({paperItemId:q.paperItemId,answerId:null,version:0,answerContent:['水']},q)).toThrow();});
 it('提交分支只含正式回执，不能继续携带题目答案或伪来源',()=>{const d=draft();const v={taskId:d.taskId,taskStudentId:d.taskStudentId,title:d.title,taskStatus:'open',answerStatus:'submitted',serverNow:studentNow,availability:'active',effectiveDeadlineAt:null,autoSubmitPending:false,canStart:false,canSave:false,canSubmit:false,readOnly:true,receipt:receipt()};expect(()=>assertView(v,d.taskId)).not.toThrow();expect(()=>assertView({...v,questions:[]},d.taskId)).toThrow();expect(()=>assertReceipt({...receipt(),submissionSource:'teacher'},d.taskId)).toThrow();});
 it('列表必须有个人有效截止和待自动收卷，服务端阶段不能按浏览器时间猜',()=>{const p=studentPage();expect(()=>assertPage(p,{page:1,pageSize:20,keyword:''})).not.toThrow();p.items[0]!.effectiveDeadlineAt=undefined as any;expect(()=>assertPage(p,{page:1,pageSize:20,keyword:''})).toThrow();});
 it('按需请求的答题说明保留多行原文，并允许空说明',()=>{
   const page=studentPage(), filters={page:1,pageSize:20,keyword:''};
   const withInstructions={...filters,includeInstructions:true};
   expect(()=>assertPage(page,withInstructions)).toThrow();
   page.items[0]!.instructions='第一行\n第二行';
   expect(()=>assertPage(page,withInstructions)).not.toThrow();
   expect(()=>assertPage(page,filters)).toThrow();
   page.items[0]!.instructions='';
   expect(()=>assertPage(page,withInstructions)).not.toThrow();
 });
 it('回执和嵌套题面拒绝白名单之外字段，不能藏入其他答案',()=>{expect(()=>assertReceipt({...receipt(),answers:['其他人的答案']},sid(1))).toThrow();const d=draft();(d.questions[0] as any).createdBy=sid(99);expect(()=>assertView(d,d.taskId)).toThrow();});
 it('待阅回执仅含成绩状态，完整成绩包含有效的本人总分，零分有效',()=>{
   const submitted=receipt(), check=(result:unknown)=>assertReceiptResult({receipt:submitted,result},sid(1));
   expect(()=>check({status:'grading'})).not.toThrow();
   expect(()=>check({status:'grading',totalScore:0})).toThrow();
   expect(()=>check({status:'graded',totalScore:0,fullScore:50})).not.toThrow();
   expect(()=>check({status:'graded',totalScore:50.01,fullScore:50})).toThrow();
   expect(()=>check({status:'graded',totalScore:43,fullScore:50,gradingDraft:{}})).toThrow();
   expect(()=>assertReceiptResult({receipt:submitted,result:{status:'grading'}},sid(9))).toThrow();
 });
 it('整卷阅完才能附上原题题号、有效本人作答和参考答案，正式零分保留',()=>{
   const submitted=receipt();
   const point={id:sid(20),name:'凸透镜的辨认',lessonName:'研究放大镜'};
   const item={question:draft().questions[1]!,answerContent:'',referenceAnswer:'A',explanation:'根据题干选出正确条件。',score:0,knowledgePoints:[point]};
   const check=(review:unknown)=>assertReceiptReview({
     receipt:submitted,result:{status:'graded',totalScore:5,fullScore:10},review,
   },sid(1));
   expect(()=>assertReceiptReview({receipt:submitted,result:{status:'grading'},review:null},sid(1))).not.toThrow();
   expect(()=>assertReceiptReview({receipt:submitted,result:{status:'grading'},review:[item]},sid(1))).toThrow();
   expect(()=>check([item])).not.toThrow();
   expect(()=>check([{...item,explanation:''}])).not.toThrow();
   expect(()=>check([{...item,explanation:null}])).toThrow();
   expect(()=>check([{...item,knowledgePoints:[]}])).not.toThrow();
   expect(()=>check([{...item,knowledgePoints:[point,point]}])).toThrow();
   expect(()=>check([{...item,knowledgePoints:[{...point,description:'内部资料'}]}])).toThrow();
   const path={unitId:sid(21),unitName:'光',unitOrder:2,lessonId:sid(22),lessonOrder:1,pointOrder:3};
   expect(()=>check([{...item,knowledgePoints:[{...point,path}]}])).not.toThrow();
   expect(()=>check([{...item,knowledgePoints:[{...point,path:{...path,lessonId:'无效编号'}}]}])).toThrow();
   expect(()=>check(null)).toThrow();
   expect(()=>check([{...item,gradingDraft:{}}])).toThrow();
   expect(()=>check([{...item,referenceAnswer:'C'}])).toThrow();
   expect(()=>check([{...item,score:5}])).toThrow();
   expect(()=>check([item,item])).toThrow();
 });
});
describe('当前页面内存恢复仓',()=>{
 it('不读取或写入任何浏览器持久化答案，核验失效后仅同人同任务可恢复',()=>{vi.stubGlobal('localStorage',{setItem:()=>{throw Error('forbidden');}});vi.stubGlobal('sessionStorage',{setItem:()=>{throw Error('forbidden');}});const value={taskStudentId:sid(2),entries:{},pendingSubmit:null};retainRecovery(owner,sid(1),value,memoryGeneration());studentIdentity(null);studentIdentity(owner);expect(readRecovery(owner,sid(1))).toEqual(value);expect(readRecovery(owner,sid(88))).toBeNull();forgetRecovery(owner,sid(1));expect(readRecovery(owner,sid(1))).toBeNull();});
 it('换人后清除旧仓，迟到旧响应不得重新写回',()=>{const old=memoryGeneration();studentIdentity(`${sid(11)}:student`);retainRecovery(owner,sid(1),{taskStudentId:sid(2),entries:{},pendingSubmit:null},old);expect(readRecovery(owner,sid(1))).toBeNull();});
});
