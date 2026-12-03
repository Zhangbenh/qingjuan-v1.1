import type { LocationQuery } from "vue-router";
import { LiveApiError } from "../http";
import { validId } from "../papers/model";
import { validateQuestion } from "../questions/model";
import { assertTaskSummary, timeToken } from "../tasks/model";
import type { TaskDetail } from "../tasks/types";
import type { GradeResult, GradingLocation, GradingQueue, Mutation, QueueFilters, StudentSnapshot, Submission, TeacherAnswer } from "./types";
export const clone = <T>(value:T):T=>JSON.parse(JSON.stringify(value));
export const equal = (a:unknown,b:unknown)=>JSON.stringify(a)===JSON.stringify(b);
const text=(value:unknown,min=0,max=10000)=>typeof value==="string"&&Array.from(value).length>=min&&Array.from(value).length<=max;
const int=(value:unknown,min=0,max=Number.MAX_SAFE_INTEGER)=>typeof value==="number"&&Number.isSafeInteger(value)&&value>=min&&value<=max;
const score=(value:unknown,max=Number.MAX_SAFE_INTEGER)=>typeof value==="number"&&Number.isFinite(value)&&value>=0&&value<=max&&/^\d+(?:\.\d{1,2})?$/.test(String(value));
const nullableScore=(value:unknown,max=Number.MAX_SAFE_INTEGER)=>value===null||score(value,max);
function only(value:unknown,keys:string[]){if(!value||typeof value!=="object"||Array.isArray(value)||Object.keys(value).some(key=>!keys.includes(key)))invalidGrading();}
export function invalidGrading():never {throw new LiveApiError(200,"INVALID_RESPONSE","阅卷数据不完整或对象不匹配，请停止操作并重新核对。");}
export function parseScore(value:string,fullScore:number,required=false):number|null {if(value===""){if(required)throw new Error("请填写得分后再确认评分，0分需明确填写。");return null;}if(!/^\d+(?:\.\d{1,2})?$/.test(value))throw new Error("得分须为非负数字，最多两位小数。");const result=Number(value);if(!score(result,fullScore))throw new Error(`得分不能超过本题满分${fullScore}分。`);return result;}
export function locationFromQuery(query:LocationQuery):GradingLocation {
  const id=(key:string)=>typeof query[key]==="string"&&validId(query[key])?query[key] as string:undefined;
  const cursor=typeof query.cursor==="string"&&query.cursor.length>=1&&query.cursor.length<=4096?query.cursor:undefined;
  const after=id("after");return{mode:query.mode==="question"?"question":"student",reviewStatus:query.reviewStatus==="graded"||query.reviewStatus==="all"?query.reviewStatus:"pending",pageSize:typeof query.pageSize==="string"&&/^[1-9]\d*$/.test(query.pageSize)&&Number(query.pageSize)<=100?Number(query.pageSize):20,...(id("classId")?{classId:id("classId")}:{}),...(id("paperItemId")?{paperItemId:id("paperItemId")}:{}),...(id("taskStudentId")?{taskStudentId:id("taskStudentId")}:{}),...(id("answerId")?{answerId:id("answerId")}:{}),...(after?{after}:cursor?{cursor}:{})};
}
export function queryFromLocation(location:GradingLocation){return Object.fromEntries(Object.entries(location).filter(([,value])=>value!==undefined&&value!=="").map(([key,value])=>[key,String(value)]));}
export function scopeKey(filters:QueueFilters){return JSON.stringify([filters.mode,filters.classId??null,filters.mode==="question"?filters.paperItemId??null:null,filters.reviewStatus,filters.pageSize]);}
function assertStudent(student:StudentSnapshot,task:TaskDetail,classId?:string){only(student,["studentId","name","number","classId","className","schoolYear","gradeLevel"]);const group=task.classes.find(c=>c.classId===student.classId);if(!validId(student.studentId)||!text(student.name,1,80)||!text(student.number,1,32)||!group||classId&&group.classId!==classId||student.className!==group.name||student.schoolYear!==group.schoolYear||student.gradeLevel!==group.gradeLevel)invalidGrading();}
export function assertTeacherAnswer(value:unknown,task:TaskDetail,expected:{answerId?:string;taskStudentId?:string;paperItemId?:string;classId?:string;includeExplanation?:boolean}={}):asserts value is TeacherAnswer {
  const keys = ["answerId","taskId","taskStudentId","paperItemId","student","order","question","fullScore","answerContent","version","score","comment","gradedBy","gradedAt","gradingSource","gradingDraft","updatedAt"];
  if (expected.includeExplanation) keys.push("explanation");
  only(value, keys);
  const a = value as TeacherAnswer & { explanation?: string };
  if (expected.includeExplanation && !text(a.explanation)) invalidGrading();
  const item=task.questions.find(q=>q.paperItemId===a.paperItemId);
  if(a.taskId!==task.taskId||!validId(a.answerId)||!validId(a.taskStudentId)||!item||a.order!==item.order||a.fullScore!==item.score||!int(a.version,1)||!nullableScore(a.score,a.fullScore)||!text(a.comment)||!timeToken(a.updatedAt)||expected.answerId&&a.answerId!==expected.answerId||expected.taskStudentId&&a.taskStudentId!==expected.taskStudentId||expected.paperItemId&&a.paperItemId!==expected.paperItemId)invalidGrading();
  assertStudent(a.student,task,expected.classId);
  try{if(a.question.questionType!==item.questionType||a.question.subject!==task.subject||!Array.isArray(a.question.knowledgePointIds)||validateQuestion({content:a.question,defaultScore:a.fullScore},{},false,a.question.knowledgePointIds.length===0))invalidGrading();}catch{invalidGrading();}
  if(!Array.isArray(a.answerContent)&&typeof a.answerContent!=="string"||Array.isArray(a.answerContent)&&!a.answerContent.every(v=>typeof v==="string"))invalidGrading();
  const type=a.question.questionType;
  if(type==="multiple"||type==="blank"){if(!Array.isArray(a.answerContent)||type==="blank"&&a.answerContent.length!==a.question.blankCount||type==="multiple"&&(new Set(a.answerContent).size!==a.answerContent.length||a.answerContent.some(id=>!a.question.options.some(o=>o.id===id))))invalidGrading();}
  else if(typeof a.answerContent!=="string"||type==="judge"&&!["","true","false"].includes(a.answerContent)||type==="single"&&a.answerContent!==""&&!a.question.options.some(o=>o.id===a.answerContent))invalidGrading();
  if(a.score===null){if(a.comment!==""||a.gradedBy!==null||a.gradedAt!==null||a.gradingSource!==null)invalidGrading();}else if(!timeToken(a.gradedAt)||(a.gradingSource==="teacher"?!validId(a.gradedBy):a.gradingSource!=="auto"||a.gradedBy!==null))invalidGrading();
  if(a.gradingDraft!==null){only(a.gradingDraft,["score","comment","authorId","savedAt"]);if(!nullableScore(a.gradingDraft.score,a.fullScore)||!text(a.gradingDraft.comment)||!validId(a.gradingDraft.authorId)||!timeToken(a.gradingDraft.savedAt))invalidGrading();}
}
export function assertSubmission(value:unknown,task:TaskDetail,taskStudentId:string,classId?:string):asserts value is Submission {
  only(value,["taskId","taskStudentId","student","submittedAt","fullScore","questionCount","gradedCount","gradingStatus","totalScore","answers"]);const s=value as Submission;
  if(s.taskId!==task.taskId||s.taskStudentId!==taskStudentId||!timeToken(s.submittedAt)||s.fullScore!==task.paper.fullScore||s.questionCount!==task.questions.length||!int(s.gradedCount,0,s.questionCount)||!Array.isArray(s.answers)||s.answers.length!==s.questionCount||new Set(s.answers.map(a=>a.answerId)).size!==s.questionCount||new Set(s.answers.map(a=>a.paperItemId)).size!==s.questionCount)invalidGrading();
  assertStudent(s.student,task,classId);s.answers.forEach(a=>{assertTeacherAnswer(a,task,{taskStudentId,classId});if(!equal(a.student,s.student))invalidGrading();});
  if(s.gradedCount!==s.answers.filter(a=>a.score!==null).length||(s.gradedCount===s.questionCount?s.gradingStatus!=="graded"||!score(s.totalScore,s.fullScore):s.gradingStatus!=="pending"||s.totalScore!==null))invalidGrading();
  if(s.totalScore!==null&&Math.round(s.totalScore*100)!==s.answers.reduce((sum,a)=>sum+Math.round(a.score!*100),0))invalidGrading();
}
export function assertQueue(value:unknown,task:TaskDetail,filters:QueueFilters):asserts value is GradingQueue {
  only(value,["mode","scope","counts","nextCursor","totalItems","items"]);const q=value as GradingQueue;
  if(filters.mode==="question"&&!task.questions.some(item=>item.paperItemId===filters.paperItemId)||q.mode!==filters.mode||q.scope?.taskId!==task.taskId||q.scope.classId!==(filters.classId??null)||q.scope.paperItemId!==(filters.mode==="question"?filters.paperItemId??null:null)||q.scope.reviewStatus!==filters.reviewStatus||!int(q.totalItems)||q.nextCursor!==null&&!text(q.nextCursor,1,4096)||!Array.isArray(q.items)||q.items.length>filters.pageSize)invalidGrading();
  only(q.scope,["taskId","classId","paperItemId","reviewStatus"]);only(q.counts,["submittedStudents","pendingStudents","gradedStudents","pendingAnswers","gradedAnswers"]);
  if(!Object.values(q.counts).every(v=>int(v))||q.counts.pendingStudents+q.counts.gradedStudents!==q.counts.submittedStudents)invalidGrading();
  const identities=new Set<string>();for(const row of q.items){assertStudent(row.student,task,filters.classId);if(!validId(row.taskStudentId)||!timeToken(row.submittedAt))invalidGrading();
    if(q.mode==="student"){if(!("questionCount"in row))invalidGrading();only(row,["taskStudentId","student","questionCount","gradedQuestionCount","pendingQuestionCount","totalScore","submittedAt"]);if(row.questionCount!==task.questions.length||!int(row.gradedQuestionCount,0,row.questionCount)||row.pendingQuestionCount!==row.questionCount-row.gradedQuestionCount||(row.pendingQuestionCount===0?!score(row.totalScore,task.paper.fullScore):row.totalScore!==null)||filters.reviewStatus==="pending"&&row.pendingQuestionCount===0||filters.reviewStatus==="graded"&&row.pendingQuestionCount!==0)invalidGrading();if(identities.has(row.taskStudentId))invalidGrading();identities.add(row.taskStudentId);}
    else{if(!("answerId"in row))invalidGrading();only(row,["answerId","taskStudentId","paperItemId","student","score","hasConfirmedGrade","hasDraft","version","submittedAt"]);if(!validId(row.answerId)||row.paperItemId!==filters.paperItemId||!int(row.version,1)||!nullableScore(row.score,task.questions.find(p=>p.paperItemId===row.paperItemId)?.score)||row.hasConfirmedGrade!==(row.score!==null)||typeof row.hasDraft!=="boolean"||filters.reviewStatus==="pending"&&row.hasConfirmedGrade||filters.reviewStatus==="graded"&&!row.hasConfirmedGrade||identities.has(row.answerId))invalidGrading();identities.add(row.answerId);}
  }
}
export function assertGradeResult(value:unknown,task:TaskDetail,mutation:Mutation,actorId:string):asserts value is GradeResult {
  only(value,["answer","progress"]);const result=value as GradeResult;assertTeacherAnswer(result.answer,task,{answerId:mutation.answerId,taskStudentId:mutation.taskStudentId,paperItemId:mutation.paperItemId});assertTaskSummary({...task,progress:result.progress});if(result.progress.expected!==task.progress.expected||result.answer.version!==mutation.expectedVersion+1||!mutationMatches(result.answer,mutation,actorId))invalidGrading();
}
export function mutationMatches(answer:TeacherAnswer,mutation:Mutation,actorId:string){if(answer.answerId!==mutation.answerId||answer.version<=mutation.expectedVersion)return false;if(mutation.kind==="discard")return answer.gradingDraft===null;if(mutation.kind==="draft")return answer.gradingDraft?.score===mutation.score&&answer.gradingDraft.comment===mutation.comment&&answer.gradingDraft.authorId===actorId;return answer.score===mutation.score&&answer.comment===mutation.comment&&answer.gradingSource==="teacher"&&answer.gradedBy===actorId&&answer.gradingDraft===null;}
