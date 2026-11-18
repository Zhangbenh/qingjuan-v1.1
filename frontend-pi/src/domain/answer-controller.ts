import type { Answer,AnswerValue,DraftRepository,Entry,Question,Receipt,Recovery,Sent,StudentApi,StudentView,VersionEntry } from "./types";
import { answerEqual,assertAnswer,assertReceipt,assertRecovery,assertView,clone,complete } from "./model";
import { ApiError,NotSentError } from "../services/api";
import type { EditorLease } from "../platform/drafts";
export interface AnswerState{lastQuestionId:string|null;view:StudentView|null;entries:Record<string,Entry>;receipt:Receipt|null;pendingSubmit:VersionEntry[]|null;loading:boolean;saving:boolean;submitting:boolean;preparing:boolean;hasLease:boolean;localSaving:number;localError:string;localSaved:boolean;error:string;notice:string;now:number|null}
export const answerState=():AnswerState=>({lastQuestionId:null,view:null,entries:{},receipt:null,pendingSubmit:null,loading:false,saving:false,submitting:false,preparing:false,hasLease:false,localSaving:0,localError:"",localSaved:false,error:"",notice:"",now:null});
export interface AnswerPorts{api:StudentApi;drafts:DraftRepository;lease:EditorLease;owner:string;taskId:string;networkReady():boolean;identityValid():boolean;monotonic?():number}
/** Pi-owned state machine; UI and authentication remain outside this class. */
export class AnswerController{
 private alive=true;private epoch=0;private sequence=0;private started=false;private queue:Promise<boolean>|null=null;private timer:ReturnType<typeof setTimeout>|undefined;private pollTimer:ReturnType<typeof setTimeout>|undefined;private pollCount=0;private anchor=0;private monotonic=0;private crossed=false;
 constructor(readonly state:AnswerState,readonly p:AnswerPorts){}
 get questions():Question[]{if(this.state.receipt)return [];return this.state.view?.answerStatus!=="submitted"?this.state.view?.questions??[]:[];}
 get dirty(){return Object.values(this.state.entries).some(e=>e.localRevision!==e.savedRevision);}
 get expired(){const d=this.state.view?.effectiveDeadlineAt;return !!d&&this.state.now!==null&&this.state.now>=Date.parse(d);}
 get canEdit(){const s=this.state,v=s.view;return this.valid()&&!s.receipt&&s.hasLease&&!!v&&v.answerStatus==="draft"&&v.canSave&&!v.readOnly&&!this.expired&&!s.pendingSubmit&&!s.preparing&&!s.submitting;}
 get completeCount(){return this.questions.filter(q=>complete(q,this.state.entries[q.paperItemId]?.value??"")).length;}
 private valid(){return this.alive&&this.p.identityValid();}
 private now(){return this.p.monotonic?.()??performance.now();}
 private record():Recovery|null{const v=this.state.view;return v&&v.answerStatus==="draft"?{schemaVersion:1,owner:this.p.owner,taskId:this.p.taskId,taskStudentId:v.taskStudentId,updatedAt:Date.now(),lastQuestionId:this.state.lastQuestionId,entries:clone(Object.fromEntries(Object.entries(this.state.entries).map(([id,e])=>[id,{...e,conflict:null,error:""}]))),pendingSubmit:clone(this.state.pendingSubmit)}:null;}
 async persist(){if(!this.valid()||this.state.receipt)return false;const record=this.record();if(!record)return false;this.state.localSaving++;this.state.localSaved=false;try{await this.p.drafts.write(record,this.epoch);if(this.valid()){this.state.localError="";this.state.localSaved=true;}return true;}catch(e){if(this.valid())this.state.localError=e instanceof Error?e.message:"本机保存失败，请勿重启或关闭页面。";return false;}finally{this.state.localSaving--;}}
 async init(){
  try{this.state.hasLease=await this.p.lease.acquire(`${this.p.owner}:${this.p.taskId}`);if(!this.valid()){this.p.lease.release();return;}if(!this.state.hasLease){this.state.error="这份试卷已在另一页面打开。请先关闭另一页面，再重新打开。";return;}this.epoch=await this.p.drafts.epoch(this.p.owner);await this.load(true);}catch(e){this.state.error=message(e);}
 }
 async load(restore=false){
  if(!this.valid()||!this.p.networkReady()||!this.state.hasLease)return;const ticket=++this.sequence;this.state.loading=true;this.state.error="";
  try{const v=await this.p.api.get(this.p.taskId);assertView(v,this.p.taskId);if(ticket!==this.sequence||!this.valid())return;
   if(v.answerStatus==="submitted"){await this.acceptReceipt(v.receipt,v.taskStudentId);return;}
   if(this.state.view&&this.state.view.taskStudentId!==v.taskStudentId)throw new Error("任务分配已变化，已停止恢复和保存。");
   if(!this.started){const record=await this.p.drafts.read(this.p.owner,this.p.taskId,v.taskStudentId);if(!this.valid()||ticket!==this.sequence)return;if(record){assertRecovery(record,this.p.owner,v);Object.assign(this.state.entries,clone(record.entries));for(const e of Object.values(this.state.entries)){e.conflict=null;e.error="";}this.state.pendingSubmit=clone(record.pendingSubmit);this.state.lastQuestionId=record.lastQuestionId;this.state.notice="已恢复本机作答，正在与服务器核对。";}this.started=true;}
   this.state.view=v;this.anchor=Date.parse(v.serverNow);this.monotonic=this.now();this.state.now=this.anchor;this.crossed=v.readOnly||!!v.effectiveDeadlineAt&&this.anchor>=Date.parse(v.effectiveDeadlineAt);
   const allowed=new Set(v.questions.map(q=>q.paperItemId));for(const item of Object.keys(this.state.entries))if(!allowed.has(item))delete this.state.entries[item];
   for(const a of v.answers){const q=v.questions.find(q=>q.paperItemId===a.paperItemId)!;const e=this.state.entries[a.paperItemId];if(e)this.reconcile(q,a,e);else this.state.entries[a.paperItemId]={value:clone(a.answerContent),saved:clone(a.answerContent),baseVersion:a.version,answerId:a.answerId,localRevision:0,savedRevision:0,sentUnknown:false,sent:null,conflict:null,error:""};}
   if(!this.state.lastQuestionId||!allowed.has(this.state.lastQuestionId))this.state.lastQuestionId=v.questions[0]?.paperItemId??null;
   if(v.autoSubmitPending&&this.pollCount<3&&!this.pollTimer){this.pollTimer=setTimeout(()=>{this.pollTimer=undefined;void this.load();},[1000,2000,5000][this.pollCount++]!);}
   if(!await this.persist())return;
   if(this.state.pendingSubmit)await this.checkReceipt();
   else if(this.canEdit&&this.p.networkReady()&&!this.queue)await this.flush();
  }catch(e){if(ticket===this.sequence&&this.valid())this.state.error=message(e);}finally{if(ticket===this.sequence)this.state.loading=false;}
 }
 private reconcile(q:Question,a:Answer,e:Entry){
  if(answerEqual(q,a.answerContent,e.value)){e.saved=clone(a.answerContent);e.baseVersion=a.version;e.answerId=a.answerId;e.savedRevision=e.localRevision;e.sentUnknown=false;e.sent=null;e.conflict=null;e.error="";return;}
  if(e.sentUnknown&&e.sent&&answerEqual(q,a.answerContent,e.sent.value)&&a.version>e.sent.baseVersion){e.saved=clone(a.answerContent);e.baseVersion=a.version;e.answerId=a.answerId;e.savedRevision=e.sent.localRevision;e.sentUnknown=false;e.sent=null;e.conflict=null;e.error="";return;}
  if(a.version===e.baseVersion&&answerEqual(q,a.answerContent,e.saved)){if(e.sentUnknown)e.error="原保存结果仍未确认，请核对或主动重试原版本。";return;}
  if(e.localRevision===e.savedRevision&&!e.sentUnknown){e.value=clone(a.answerContent);e.saved=clone(a.answerContent);e.baseVersion=a.version;e.answerId=a.answerId;e.error="";return;}
  e.conflict=clone(a);e.sentUnknown=false;e.sent=null;e.error="服务器答案发生变化，请选择保留哪一份。";
 }
 selectQuestion(id:string){if(this.questions.some(q=>q.paperItemId===id)){this.state.lastQuestionId=id;void this.persist();}}
 update(item:string,value:AnswerValue){const e=this.state.entries[item];if(!e||!this.canEdit||e.conflict)return;const q=this.questions.find(q=>q.paperItemId===item)!;if(answerEqual(q,e.value,value))return;e.value=clone(value);e.localRevision++;e.error="";void this.persist();clearTimeout(this.timer);this.timer=setTimeout(()=>{if(this.p.networkReady())void this.flush();},800);}
 flush():Promise<boolean>{clearTimeout(this.timer);if(this.queue)return this.queue;const op=Promise.resolve().then(()=>this.drain());this.queue=op;void op.finally(()=>{if(this.queue===op)this.queue=null;});return op;}
 private async drain(){if(!this.valid()||!this.canWrite())return !this.dirty;this.state.saving=true;try{while(this.canWrite()){
  const q=this.questions.find(q=>{const e=this.state.entries[q.paperItemId];return e&&e.localRevision!==e.savedRevision&&!e.sentUnknown&&!e.conflict&&!e.error;});if(!q)break;
  const e=this.state.entries[q.paperItemId]!;if(!await this.send(q,e,{value:clone(e.value),baseVersion:e.baseVersion,localRevision:e.localRevision}))return false;
 }return Object.values(this.state.entries).every(e=>e.localRevision===e.savedRevision&&!e.sentUnknown&&!e.conflict);}finally{this.state.saving=false;}}
 private canWrite(){const v=this.state.view;return this.valid()&&!this.state.receipt&&this.state.hasLease&&this.p.networkReady()&&!!v&&v.answerStatus==="draft"&&v.canSave&&!v.readOnly&&!this.expired&&!this.state.pendingSubmit&&!this.state.submitting;}
 private async send(q:Question,e:Entry,sent:Sent){
  e.sent=clone(sent);e.sentUnknown=true;if(!await this.persist())return false;if(!this.canWrite()){e.sentUnknown=false;e.sent=null;await this.persist();return false;}
  try{const a=await this.p.api.save(this.p.taskId,q.paperItemId,sent.value,sent.baseVersion);assertAnswer(a,q);if(!Number.isFinite(Date.parse(a.savedAt)))throw new ApiError(200,"INVALID_RESPONSE","保存回执时间不完整。");if(!answerEqual(q,a.answerContent,sent.value)||a.version<=sent.baseVersion)throw new ApiError(200,"INVALID_RESPONSE","保存回执与发出的答案不匹配。");if(!this.valid())return false;e.saved=clone(a.answerContent);e.baseVersion=a.version;e.answerId=a.answerId;e.savedRevision=sent.localRevision;e.sentUnknown=false;e.sent=null;e.error="";return await this.persist();}
  catch(err){if(!this.valid())return false;if(err instanceof NotSentError){e.sentUnknown=false;e.sent=null;}else if(err instanceof ApiError&&err.status>=400&&err.status<500){e.sentUnknown=false;e.sent=null;e.error=message(err);if(["VERSION_CONFLICT","TASK_CLOSED","STATE_CONFLICT"].includes(err.code))await this.load();}else e.error="保存结果尚未确认。输入已留在本机，请先核对服务器。";await this.persist();return false;}
 }
 async retrySave(item:string){await this.load();if(!this.canWrite())return;const q=this.questions.find(q=>q.paperItemId===item),e=this.state.entries[item];if(!q||!e||e.conflict)return;const original=e.sentUnknown?e.sent:null;e.error="";if(original){this.state.saving=true;try{await this.send(q,e,original);}finally{this.state.saving=false;}}else await this.flush();}
 async resolveConflict(item:string,choice:"server"|"mine"){if(!this.canEdit)return;const e=this.state.entries[item],server=e?.conflict;if(!e||!server)return;const own=clone(e.value);e.saved=clone(server.answerContent);e.baseVersion=server.version;e.answerId=server.answerId;e.localRevision++;e.savedRevision=choice==="server"?e.localRevision:e.localRevision-1;e.value=choice==="server"?clone(server.answerContent):own;e.conflict=null;e.sentUnknown=false;e.sent=null;e.error="";if(await this.persist()&&choice==="mine")await this.flush();}
 async submit(){if(!this.canEdit||this.state.preparing)return;this.state.preparing=true;try{if(!await this.flush()||!this.canWrite())return;const versions=this.questions.map(q=>({paperItemId:q.paperItemId,version:this.state.entries[q.paperItemId]!.baseVersion}));await this.sendSubmit(versions,false);}finally{this.state.preparing=false;}}
 private async sendSubmit(versions:VersionEntry[],wasUnknown:boolean){
  if(!this.valid()||!this.p.networkReady()||this.state.submitting)return;this.state.pendingSubmit=clone(versions);if(!await this.persist())return;this.state.submitting=true;
  try{const r=await this.p.api.submit(this.p.taskId,versions);if(this.valid())await this.acceptReceipt(r,this.state.view?.taskStudentId);}
  catch(e){if(!this.valid())return;if(!wasUnknown&&(e instanceof NotSentError||e instanceof ApiError&&e.status>=400&&e.status<500)){this.state.pendingSubmit=null;await this.persist();this.state.error=message(e);await this.load();}else this.state.error="交卷结果尚未确认。正在保留原版本清单，请核对回执。";}finally{this.state.submitting=false;}
 }
 async checkReceipt(){if(!this.valid()||!this.p.networkReady())return;try{const r=await this.p.api.receipt(this.p.taskId);if(this.valid())await this.acceptReceipt(r,this.state.view?.taskStudentId);}catch(e){if(!(e instanceof ApiError&&e.code==="NOT_SUBMITTED"))this.state.error=message(e);else this.state.notice="服务器暂未确认交卷。请继续核对，或明确重试原交卷；不会自动重发。";}}
 async checkResult(){clearTimeout(this.pollTimer);this.pollTimer=undefined;this.pollCount=0;if(this.state.pendingSubmit){await this.checkReceipt();if(this.state.receipt)return;}await this.load();}
 async retrySubmit(){const versions=this.state.pendingSubmit;if(versions)await this.sendSubmit(clone(versions),true);}
 private async acceptReceipt(value:unknown,assignment?:string){assertReceipt(value,this.p.taskId,assignment);this.sequence++;this.state.loading=false;this.state.receipt=value;this.state.pendingSubmit=null;this.state.entries={};clearTimeout(this.timer);try{await this.p.drafts.remove(this.p.owner,this.p.taskId,value.taskStudentId,this.epoch);}catch(e){this.state.localError="回执已确认，本机记录清理待重试。";}this.state.error="";}
 tick(){if(!this.state.view||this.state.now===null)return;this.state.now=this.anchor+Math.max(0,this.now()-this.monotonic);if(this.expired&&!this.crossed){this.crossed=true;clearTimeout(this.timer);this.state.notice="时间已到。未上传的修改不会计入自动收卷，请联网核对回执。";if(this.p.networkReady())void this.load();}}
 async dispose(){clearTimeout(this.timer);clearTimeout(this.pollTimer);await this.persist();this.alive=false;this.sequence++;this.p.lease.release();}
}
export function message(e:unknown){return e instanceof Error?e.message:"操作未完成，请重新核对。";}
