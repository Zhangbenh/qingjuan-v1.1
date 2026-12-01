import type { Answer,AnswerValue,Question,Receipt,Recovery,StudentView,Summary,VersionEntry } from "./types";
export const clone=<T>(v:T):T=>JSON.parse(JSON.stringify(v));
export const equal=(a:unknown,b:unknown)=>JSON.stringify(a)===JSON.stringify(b);
const obj=(v:unknown):v is Record<string,any>=>!!v&&typeof v==="object"&&!Array.isArray(v);
const id=(v:unknown):v is string=>typeof v==="string"&&/^[0-9a-f]{8}-[0-9a-f-]{27}$/i.test(v);
const int=(v:unknown)=>typeof v==="number"&&Number.isSafeInteger(v)&&v>=0;
const time=(v:unknown)=>typeof v==="string"&&Number.isFinite(Date.parse(v));
function need(ok:unknown):asserts ok{if(!ok)throw new Error("服务器或本机数据不完整，已停止写入，请重新核对。");}
function privateFields(v:unknown){if(Array.isArray(v))v.forEach(privateFields);else if(obj(v))for(const [k,x] of Object.entries(v)){need(!["referenceAnswer","rubric","gradingDraft","gradedBy","totalScore","knowledgeTags","knowledgeGroups","knowledgePointIds","loginName"].includes(k));privateFields(x);}}
export function validValue(q:Question,v:unknown):v is AnswerValue{
 if(q.questionType==="multiple")return Array.isArray(v)&&v.every(x=>typeof x==="string"&&q.options.some(o=>o.id===x))&&new Set(v).size===v.length;
 if(q.questionType==="blank")return Array.isArray(v)&&v.length===q.blankCount&&v.every(x=>typeof x==="string");
 return typeof v==="string"&&(q.questionType==="single"?(v===""||q.options.some(o=>o.id===v)):q.questionType!=="judge"||["","true","false"].includes(v));
}
export function answerEqual(q:Question,a:AnswerValue,b:AnswerValue){return q.questionType==="multiple"&&Array.isArray(a)&&Array.isArray(b)?equal([...a].sort(),[...b].sort()):equal(a,b);}
export function assertAnswer(a:unknown,q:Question):asserts a is Answer{need(obj(a)&&a.paperItemId===q.paperItemId&&int(a.version)&&(a.answerId===null?a.version===0:id(a.answerId)&&a.version>0)&&validValue(q,a.answerContent));}
export function assertReceipt(v:unknown,task:string,assignment?:string):asserts v is Receipt{privateFields(v);need(obj(v)&&v.taskId===task&&id(v.taskStudentId)&&(!assignment||v.taskStudentId===assignment)&&typeof v.title==="string"&&v.status==="submitted"&&time(v.submittedAt)&&["student","timeout","teacher_close",null].includes(v.submissionSource));}
const submissionSourceLabels = {
  student: "学生主动交卷",
  timeout: "到时自动收卷",
  teacher_close: "教师结束后自动交卷",
};
export function formatSubmissionSource(source: Receipt["submissionSource"]) {
  return submissionSourceLabels[source ?? "student"];
}
export function assertView(v:unknown,task:string):asserts v is StudentView{
 privateFields(v);need(obj(v)&&v.taskId===task&&id(v.taskStudentId)&&typeof v.title==="string"&&["open","closed"].includes(v.taskStatus)&&["active","scheduled","expired","closed"].includes(v.availability)&&time(v.serverNow)&&[v.canStart,v.canSave,v.canSubmit,v.readOnly,v.autoSubmitPending].every(x=>typeof x==="boolean")&&(v.effectiveDeadlineAt===null||time(v.effectiveDeadlineAt)));
 if(v.answerStatus==="submitted"){assertReceipt(v.receipt,task,v.taskStudentId);need(v.readOnly&&!v.canStart&&!v.canSave&&!v.canSubmit&&!('questions'in v)&&!('answers'in v));return;}
 need(["not_started","draft"].includes(v.answerStatus)&&Array.isArray(v.questions)&&Array.isArray(v.answers)&&int(v.questionCount)&&v.questionCount>0&&typeof v.instructions==="string");
 need(new Set(v.questions.map((q:any)=>q.paperItemId)).size===v.questions.length&&new Set(v.answers.map((a:any)=>a.paperItemId)).size===v.answers.length&&v.questions.length===v.answers.length);
 for(const q of v.questions){need(obj(q)&&id(q.paperItemId)&&["single","multiple","judge","blank","essay"].includes(q.questionType)&&Array.isArray(q.stem)&&Array.isArray(q.options)&&int(q.blankCount));for(const b of [...q.stem,...q.options.flatMap((o:any)=>{need(obj(o)&&typeof o.id==="string"&&Array.isArray(o.content));return o.content;})])need(obj(b)&&(b.type==="text"?typeof b.text==="string":b.type==="image"&&id(b.mediaId)));assertAnswer(v.answers.find((a:any)=>a.paperItemId===q.paperItemId),q as unknown as Question);}
 if(v.answerStatus==="draft")need(!v.canStart&&v.canSave===v.canSubmit&&v.readOnly!==v.canSave&&((v.taskStatus==="closed"||v.availability!=="active"||v.autoSubmitPending)?v.readOnly:true));
 else need(v.readOnly&&!v.canSave&&!v.canSubmit);
}
export function assertPage(v:unknown):asserts v is {items:Summary[];page:number;pageSize:number;total:number;serverNow:string}{privateFields(v);need(obj(v)&&Array.isArray(v.items)&&int(v.total)&&time(v.serverNow));for(const t of v.items)need(obj(t)&&id(t.taskId)&&id(t.taskStudentId)&&typeof t.title==="string"&&["not_started","draft","submitted"].includes(t.answerStatus));}
export function assertRecovery(r:Recovery,owner:string,v:StudentView){
 need(r.schemaVersion===1&&r.owner===owner&&r.taskId===v.taskId&&r.taskStudentId===v.taskStudentId&&obj(r.entries));if(v.answerStatus==="submitted")return;
 for(const [item,e] of Object.entries(r.entries)){const q=v.questions.find(q=>q.paperItemId===item);need(q&&obj(e)&&validValue(q,e.value)&&validValue(q,e.saved)&&int(e.baseVersion)&&int(e.localRevision)&&int(e.savedRevision)&&e.savedRevision<=e.localRevision&&typeof e.sentUnknown==="boolean");assertAnswer({paperItemId:item,answerId:e.answerId,answerContent:e.saved,version:e.baseVersion},q);if(e.sentUnknown)need(e.sent&&validValue(q,e.sent.value)&&int(e.sent.baseVersion)&&int(e.sent.localRevision)&&e.sent.localRevision<=e.localRevision);}
 if(r.pendingSubmit!==null)assertVersions(r.pendingSubmit,v.questions);
}
export function assertVersions(versions:VersionEntry[],questions:Question[]){need(Array.isArray(versions)&&versions.length===questions.length&&new Set(versions.map(x=>x.paperItemId)).size===questions.length&&versions.every(x=>questions.some(q=>q.paperItemId===x.paperItemId)&&int(x.version)));}
export function complete(q:Question,v:AnswerValue){return q.questionType==="blank"?Array.isArray(v)&&v.length===q.blankCount&&v.every(x=>x.trim()):Array.isArray(v)?v.length>0:v.trim().length>0;}
