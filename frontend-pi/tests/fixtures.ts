import type { DraftView,Receipt,Recovery } from "../src/domain/types";
export const id=(n:number)=>`10000000-0000-4000-8000-${String(n).padStart(12,'0')}`;
export const owner=`${id(90)}:student`,now='2026-11-13T08:00:00.000Z';
export function draft():DraftView{return {taskId:id(1),taskStudentId:id(2),title:'五种题型练习',paperTitle:'练习',subject:'科学',instructions:'独立完成',taskStatus:'open',answerStatus:'draft',publishedAt:now,questionCount:5,fullScore:10,opensAt:null,closesAt:null,timeLimitMinutes:null,availability:'active',serverNow:now,startedAt:now,savedAt:null,effectiveDeadlineAt:null,autoSubmitPending:false,readOnly:false,canStart:false,canSave:true,canSubmit:true,questions:[
 {paperItemId:id(3),order:1,questionType:'single',stem:[{type:'text',text:'选择正确的实验方法。'},{type:'image',mediaId:id(50),alt:'实验图'}],options:[{id:'A',content:[{type:'text',text:'保持其他条件相同'}]},{id:'B',content:[{type:'text',text:'改变所有条件'}]}],blankCount:0,score:2},
 {paperItemId:id(4),order:2,questionType:'multiple',stem:[{type:'text',text:'选择需要保持相同的条件。'}],options:[{id:'A',content:[{type:'text',text:'温度'}]},{id:'B',content:[{type:'text',text:'水量'}]}],blankCount:0,score:2},
 {paperItemId:id(5),order:3,questionType:'judge',stem:[{type:'text',text:'实验需要重复测量。'}],options:[],blankCount:0,score:2},
 {paperItemId:id(6),order:4,questionType:'blank',stem:[{type:'text',text:'填写两个观察结果。'}],options:[],blankCount:2,score:2},
 {paperItemId:id(7),order:5,questionType:'essay',stem:[{type:'text',text:'请说明实验理由。'}],options:[],blankCount:0,score:2}
 ],answers:[3,4,5,6,7].map(n=>({paperItemId:id(n),answerId:null,answerContent:n===4?[]:n===6?['','']:'',version:0}))};}
export const receipt=():Receipt=>({taskId:id(1),taskStudentId:id(2),title:'五种题型练习',status:'submitted',submittedAt:now,submissionSource:'student'});
export function recovery():Recovery{return{schemaVersion:1,owner,taskId:id(1),taskStudentId:id(2),updatedAt:Date.now(),lastQuestionId:id(7),pendingSubmit:null,entries:{[id(7)]:{value:'离线草稿',saved:'',baseVersion:0,answerId:null,localRevision:1,savedRevision:0,sentUnknown:false,sent:null,conflict:null,error:''}}};}
