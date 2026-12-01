export type AnswerValue=string|string[];
export type Block={type:"text";text:string}|{type:"image";mediaId:string;alt?:string};
export interface Question{paperItemId:string;order:number;questionType:"single"|"multiple"|"judge"|"blank"|"essay";stem:Block[];options:{id:string;content:Block[]}[];blankCount:number;score:number}
export interface Answer{paperItemId:string;answerId:string|null;answerContent:AnswerValue;version:number}
export interface SavedAnswer extends Answer{savedAt:string}
export interface Receipt{taskId:string;taskStudentId:string;title:string;status:"submitted";submittedAt:string;submissionSource:"student"|"timeout"|"teacher_close"|null}
export interface Summary{taskId:string;taskStudentId:string;title:string;paperTitle:string;subject:string;taskStatus:"open"|"closed";answerStatus:"not_started"|"draft"|"submitted";questionCount:number;fullScore:number;publishedAt:string;submittedAt:string|null;opensAt:string|null;closesAt:string|null;timeLimitMinutes:number|null;availability:"active"|"scheduled"|"expired"|"closed";effectiveDeadlineAt:string|null;autoSubmitPending:boolean}
export interface ViewBase{taskId:string;taskStudentId:string;title:string;taskStatus:"open"|"closed";answerStatus:Summary["answerStatus"];readOnly:boolean;canStart:boolean;canSave:boolean;canSubmit:boolean;serverNow:string;availability:Summary["availability"];effectiveDeadlineAt:string|null;autoSubmitPending:boolean}
export interface DraftView extends ViewBase{answerStatus:"not_started"|"draft";paperTitle:string;subject:string;instructions:string;publishedAt:string;questionCount:number;fullScore:number;opensAt:string|null;closesAt:string|null;timeLimitMinutes:number|null;startedAt:string|null;savedAt:string|null;questions:Question[];answers:Answer[]}
export type StudentView=DraftView|(ViewBase&{answerStatus:"submitted";receipt:Receipt});
export interface VersionEntry{paperItemId:string;version:number}
export interface Sent{value:AnswerValue;baseVersion:number;localRevision:number}
export interface Entry{value:AnswerValue;saved:AnswerValue;baseVersion:number;answerId:string|null;localRevision:number;savedRevision:number;sentUnknown:boolean;sent:Sent|null;conflict:Answer|null;error:string}
export interface Recovery{schemaVersion:1;owner:string;taskId:string;taskStudentId:string;updatedAt:number;lastQuestionId:string|null;entries:Record<string,Entry>;pendingSubmit:VersionEntry[]|null}
export interface StudentApi{get(id:string):Promise<StudentView>;save(task:string,item:string,value:AnswerValue,version:number):Promise<SavedAnswer>;submit(task:string,versions:VersionEntry[]):Promise<Receipt>;receipt(task:string):Promise<Receipt>}
export interface DraftRepository{epoch(owner:string):Promise<number>;read(owner:string,task:string,assignment:string):Promise<Recovery|null>;write(record:Recovery,epoch:number):Promise<void>;remove(owner:string,task:string,assignment:string,epoch:number):Promise<void>;list(owner:string):Promise<Recovery[]>;clearOwner(owner:string):Promise<void>}
