import { computed, inject, onScopeDispose, reactive, ref, shallowRef, watch } from "vue";
import { onBeforeRouteLeave } from "vue-router";
import { ElMessageBox } from "element-plus";
import { useLiveSession } from "../session";
import { LiveApiError, StaleSessionError, liveErrorMessage } from "../http";
import { useUnsavedDecision } from "../../shared/composables/useUnsavedDecision";
import { registerExitCheck } from "../roster/draft-guard";
import { useTaskClock } from "../tasks/timing";
import { useStudentApi } from "./api";
import { assertReceipt, assertSaved, assertSubmissionStatus, assertView, clone, complete, equal } from "./model";
import { forgetRecovery, memoryGeneration, readRecovery, retainRecovery, updateRecovery, type AnswerEntry } from "./memory";
import type { AnswerValue, Receipt, StudentAnswer, StudentView, VersionEntry } from "./types";

const submissionCheckInterval = 2000;

function rejectedBySession(failure: unknown) {
  return failure instanceof LiveApiError && (
    failure.status === 401 && ["SESSION_EXPIRED", "SESSION_REQUIRED"].includes(failure.code) ||
    failure.status === 403 && failure.code === "CSRF_INVALID"
  );
}

export function useStudentAnswers(taskId:string) {
  const session=useLiveSession(),api=useStudentApi(),owner=session.principalKey??"",generation=memoryGeneration();
  const recoverySource = Symbol();
  const view=shallowRef<StudentView|null>(null),receipt=shallowRef<Receipt|null>(null),entries=reactive<Record<string,AnswerEntry>>({});
  const loading=ref(false),saving=ref(false),submitting=ref(false),preparing=ref(false),leaving=ref(false),error=ref(""),notice=ref(""),pendingSubmit=shallowRef<VersionEntry[]|null>(null);
  let alive=true,retain=true,sequence=0,controller:AbortController|undefined,pollTimer:ReturnType<typeof setTimeout>|undefined,pollAttempt=0,queue:Promise<boolean>|null=null,exitPromise:Promise<boolean>|null=null;
  let statusTimer: ReturnType<typeof setTimeout> | undefined;
  let statusRequest: AbortController | undefined;
  const saveTimers=new Map<string,ReturnType<typeof setTimeout>>(),readyAnswers=new Set<string>();
  const restoredAnswers=reactive(new Set<string>());
  const recovery=readRecovery(owner,taskId),decision=useUnsavedDecision();
  const clock=useTaskClock(()=>view.value&&view.value.answerStatus!=="submitted"?[view.value.opensAt,view.value.closesAt,view.value.effectiveDeadlineAt??null].filter((v):v is string=>v!==null):[],async()=>{await load();});
  const questions=computed(()=>view.value&&view.value.answerStatus!=="submitted"?view.value.questions:[]);
  const dirty=computed(()=>Object.values(entries).some(e=>e.revision!==e.savedRevision));
  const remaining=computed(()=>{const deadline=view.value&&view.value.answerStatus!=="submitted"?view.value.effectiveDeadlineAt:null;return deadline&&clock.now.value!==null?Math.max(0,Date.parse(deadline)-clock.now.value):null;});
  const locallyExpired=computed(()=>remaining.value!==null&&remaining.value<=0);
  const writeBlocked=computed(()=>!view.value||view.value.answerStatus!=="draft"||view.value.readOnly||locallyExpired.value||!!pendingSubmit.value||submitting.value||session.checking||!!session.error||!sameOwner());
  const readOnly=computed(()=>writeBlocked.value||preparing.value||leaving.value);
  const allAnswered = computed(() => questions.value.length > 0
    && questions.value.every(q => complete(q, entries[q.paperItemId]?.value ?? "")));
  const unsavedCount=computed(()=>Object.values(entries).filter(e=>e.revision!==e.savedRevision).length);
  const recoveredReady=computed(()=>[...restoredAnswers].filter(id=>{
    const entry=entries[id];
    return entry && entry.revision!==entry.savedRevision && !entry.saving && !entry.unknown && !entry.conflict && !entry.error;
  }));
  const canSaveRecovered=computed(()=>!readOnly.value && view.value?.canSave===true && recoveredReady.value.length>0);
  const saveLabel=computed(()=>Object.values(entries).some(e=>e.conflict)?"答案发生冲突，请核对":Object.values(entries).some(e=>e.unknown&&!e.saving)?"保存结果待核对":Object.values(entries).some(e=>e.error)?"保存失败，输入保留在当前页面":saving.value?"正在保存…":recoveredReady.value.length?"恢复的答案尚未保存":dirty.value?"有修改，等待自动保存":Object.values(entries).every(e=>e.version===0)?"尚未作答":"已保存至服务器");
  function sameOwner(){return alive&&session.principalKey===owner&&!!session.user&&!session.checking&&!session.error&&memoryGeneration()===generation;}
  function stash(){if(alive&&retain&&view.value)retainRecovery(owner,taskId,{taskStudentId:view.value.taskStudentId,entries,pendingSubmit:pendingSubmit.value},generation,recoverySource);}
  function clearTimer(id?:string){if(id!==undefined){const timer=saveTimers.get(id);if(timer!==undefined)clearTimeout(timer);saveTimers.delete(id);}else{for(const timer of saveTimers.values())clearTimeout(timer);saveTimers.clear();}}
  function stopPoll(){if(pollTimer!==undefined)clearTimeout(pollTimer);pollTimer=undefined;}
  function acceptReceipt(value: unknown) {
    if (receipt.value) return;
    assertReceipt(value, taskId, view.value?.taskStudentId);
    const previous = view.value;
    sequence++;
    controller?.abort();
    loading.value = false;
    error.value = "";
    receipt.value = value;
    if (previous) view.value = {taskId,taskStudentId:value.taskStudentId,title:value.title,taskStatus:previous.taskStatus,serverNow:previous.serverNow,availability:previous.availability,effectiveDeadlineAt:previous.effectiveDeadlineAt,autoSubmitPending:false,answerStatus:"submitted",receipt:value,canStart:false,canSave:false,canSubmit:false,readOnly:true};
    pendingSubmit.value = null;
    retain = false;
    forgetRecovery(owner, taskId);
    clearTimer();
    readyAnswers.clear();
    stopPoll();
    stopSubmissionWatch();
    decision.settle("discard");
    for (const id of Object.keys(entries)) delete entries[id];
  }
  function reconcile(server:StudentAnswer,entry:AnswerEntry){
    if(server.version<Math.max(entry.version,entry.conflict?.version??0))return;
    if(equal(server.answerContent,entry.value)){entry.saved=clone(server.answerContent);entry.version=server.version;entry.answerId=server.answerId;entry.savedRevision=entry.revision;entry.unknown=false;entry.conflict=null;entry.error="";entry.sent=null;return;}
    if(entry.unknown&&entry.sent&&equal(server.answerContent,entry.sent.value)&&server.version>entry.sent.version){entry.saved=clone(server.answerContent);entry.savedRevision=entry.sent.revision;entry.version=server.version;entry.answerId=server.answerId;entry.unknown=false;entry.error="";entry.sent=null;return;}
    if(equal(server.answerContent,entry.saved)&&server.version===entry.version){if(entry.unknown&&!entry.saving)entry.error="原保存结果仍未确认，可主动重试原版本；不会自动重发。";return;}
    if(entry.revision===entry.savedRevision&&!entry.unknown){entry.value=clone(server.answerContent);entry.saved=clone(server.answerContent);entry.version=server.version;entry.answerId=server.answerId;entry.conflict=null;entry.error="";return;}
    entry.conflict=clone(server);entry.unknown=false;entry.error="另一个页面修改了这道题，请比较后选择。";
  }
  function apply(value:StudentView){
    view.value=value;clock.sync(value.serverNow);
    if(value.answerStatus==="submitted"){acceptReceipt(value.receipt);return;}
    if(recovery&&recovery.taskStudentId===value.taskStudentId&&!Object.keys(entries).length){
      Object.assign(entries,clone(recovery.entries));
      for(const [id,entry] of Object.entries(entries)){
        entry.saving=false;
        if(entry.revision!==entry.savedRevision)restoredAnswers.add(id);
      }
      pendingSubmit.value=clone(recovery.pendingSubmit);
    }
    const allowed=new Set(value.questions.map(q=>q.paperItemId));for(const id of Object.keys(entries))if(!allowed.has(id))delete entries[id];
    for(const server of value.answers){const old=entries[server.paperItemId];if(old)reconcile(server,old);else entries[server.paperItemId]={value:clone(server.answerContent),saved:clone(server.answerContent),version:server.version,answerId:server.answerId,revision:0,savedRevision:0,saving:false,unknown:false,error:"",conflict:null,sent:null};}
    for(const id of restoredAnswers)if(!entries[id]||entries[id]!.revision===entries[id]!.savedRevision)restoredAnswers.delete(id);
    stash();schedulePoll();startQueue();
  }
  function schedulePoll(){
    if(!view.value||view.value.answerStatus!=="draft"||!view.value.autoSubmitPending){stopPoll();pollAttempt=0;return;}
    if(pollTimer!==undefined||pollAttempt>=3)return;const delay=[1000,2000,5000][pollAttempt++]!;
    pollTimer=setTimeout(()=>{pollTimer=undefined;if(sameOwner())void load();},delay);
  }
  const pageVisible = () => typeof document === "undefined" || document.visibilityState === "visible";
  function canWatchSubmission() {
    return sameOwner() && view.value?.answerStatus === "draft" && view.value.taskStatus === "open"
      && !view.value.autoSubmitPending && !locallyExpired.value;
  }
  function stopSubmissionWatch() {
    clearTimeout(statusTimer);
    statusTimer = undefined;
    statusRequest?.abort();
    statusRequest = undefined;
  }
  function scheduleSubmissionWatch(delay = submissionCheckInterval) {
    if (!canWatchSubmission() || !pageVisible() || statusTimer !== undefined || statusRequest) return;
    statusTimer = setTimeout(() => { statusTimer = undefined; void readSubmissionStatus(); }, delay);
  }
  async function readSubmissionStatus() {
    const taskStudentId = view.value?.taskStudentId;
    if (!taskStudentId || !canWatchSubmission() || !pageVisible() || statusRequest) return;
    const request = new AbortController();
    statusRequest = request;
    const timeout = setTimeout(() => request.abort(), 5000);
    let delay = submissionCheckInterval;
    try {
      const result = await api.submissionStatus(taskId, request.signal);
      if (request.signal.aborted || !canWatchSubmission() || !pageVisible()) return;
      assertSubmissionStatus(result, taskId, taskStudentId);
      // Manual and timed submissions keep their own receipt checks.
      if (result.receipt?.submissionSource === "teacher_close") acceptReceipt(result.receipt);
      else if (result.receipt) stopSubmissionWatch();
    } catch (failure) {
      delay = Math.max(5, failure instanceof LiveApiError ? failure.retryAfterSeconds ?? 0 : 0) * 1000;
    } finally {
      clearTimeout(timeout);
      if (statusRequest === request) {
        statusRequest = undefined;
        scheduleSubmissionWatch(delay);
      }
    }
  }
  function watchVisibleSubmission() {
    if (pageVisible()) scheduleSubmissionWatch();
    else stopSubmissionWatch();
  }
  async function load(){
    if(!sameOwner())return false;if(receipt.value)return true;controller?.abort();const abort=new AbortController();controller=abort;const ticket=++sequence;
    loading.value=true;error.value="";
    try{const value=await api.get(taskId,abort.signal);assertView(value,taskId);if(ticket!==sequence||!sameOwner())return false;apply(value);return true;}
    catch(failure){if(ticket===sequence&&!abort.signal.aborted&&!(failure instanceof StaleSessionError))error.value=liveErrorMessage(failure);return false;}
    finally{if(ticket===sequence)loading.value=false;if(sameOwner())schedulePoll();}
  }
  function update(id:string,value:AnswerValue){const e=entries[id];if(!e||readOnly.value||e.conflict||equal(e.value,value))return;e.value=clone(value);e.revision++;e.error="";stash();clearTimer(id);if(!restoredAnswers.has(id))saveTimers.set(id,setTimeout(()=>{saveTimers.delete(id);queueSave(id);},1000));}
  /** Browsing another question never waits for the network. All writes still share one queue. */
  function queueSave(id:string){
    clearTimer(id);
    if(!alive||session.principalKey!==owner||memoryGeneration()!==generation||!entries[id]||restoredAnswers.has(id))return;
    if(entries[id]!.revision!==entries[id]!.savedRevision)readyAnswers.add(id);
    startQueue();
  }
  function startQueue(){
    if(queue||!readyAnswers.size||!sameOwner()||writeBlocked.value)return;
    const operation=Promise.resolve().then(()=>drain()).catch(()=>{error.value="自动保存未完成，答案仍保留在当前页面，请核对保存状态。";return false;});
    queue=operation;
    void operation.then(()=>{if(queue===operation)queue=null;if(readyAnswers.size)startQueue();});
  }
  function saved(ids=Object.keys(entries)){return ids.every(id=>{const e=entries[id];return !e||e.revision===e.savedRevision&&!e.unknown&&!e.conflict&&!e.error;});}
  async function drain():Promise<boolean>{
    if(!sameOwner()||writeBlocked.value)return !dirty.value;
    saving.value=true;
    try{
      while(sameOwner()&&!writeBlocked.value&&readyAnswers.size){
        const id=readyAnswers.values().next().value!;readyAnswers.delete(id);
        const q=questions.value.find(q=>q.paperItemId===id),e=entries[id];
        if(!q||!e||e.revision===e.savedRevision||e.unknown||e.conflict||e.error)continue;
        const snapshot={value:clone(e.value),version:e.version,revision:e.revision};e.sent=snapshot;e.unknown=true;e.saving=true;stash();
        try{
          const result=await api.save(taskId,q.paperItemId,snapshot.value,snapshot.version);if(receipt.value||!sameOwner())return false;assertSaved(result,q);
          const sameAnswer=q.questionType==="multiple"&&Array.isArray(snapshot.value)&&Array.isArray(result.answerContent)?equal([...snapshot.value].sort(),[...result.answerContent].sort()):equal(snapshot.value,result.answerContent);
          if(!sameAnswer)throw new LiveApiError(200,"INVALID_RESPONSE","保存回执答案与请求不一致，请核对。");
          if(result.version<=snapshot.version)throw new LiveApiError(200,"INVALID_RESPONSE","保存版本没有推进，请核对。");
          // A concurrent read can already have adopted a newer server version.
          if(result.version>=e.version){e.version=result.version;e.answerId=result.answerId;e.saved=clone(result.answerContent);e.savedRevision=snapshot.revision;e.unknown=false;if(!e.conflict)e.error="";e.sent=null;restoredAnswers.delete(id);}
        }
        catch(failure){
          if(receipt.value)return false;
          if(rejectedBySession(failure)){
            const markNotSaved=(entry:AnswerEntry|undefined)=>{
              if(!entry?.unknown||entry.sent?.revision!==snapshot.revision||entry.sent.version!==snapshot.version)return;
              entry.unknown=false;entry.sent=null;entry.error="";entry.saving=false;
            };
            markNotSaved(e);
            restoredAnswers.add(id);readyAnswers.delete(id);clearTimer(id);
            if(!alive)updateRecovery(owner,taskId,recoverySource,data=>markNotSaved(data.entries[id]));
            return false;
          }
          if(!sameOwner())return false;
          const alreadyConfirmed=e.version>snapshot.version&&e.savedRevision>=snapshot.revision;
          const currentConflict=entries[id]?.conflict;
          const newerConflict=!!currentConflict&&currentConflict.version>snapshot.version;
          // A read can confirm the write before its delayed response fails.
          if(!alreadyConfirmed&&!newerConflict){
            if(failure instanceof LiveApiError&&failure.status>=400&&failure.status<500){e.unknown=false;e.sent=null;e.error=liveErrorMessage(failure);if(["VERSION_CONFLICT","TASK_CLOSED","STATE_CONFLICT"].includes(failure.code))await load();}
            else e.error="保存结果尚未确认，当前输入保留。请核对服务器，或主动重试原版本。";
          }
          stash();
        }
        finally{e.saving=false;stash();}
        if(e.revision!==e.savedRevision&&!e.unknown&&!e.conflict&&!e.error&&!restoredAnswers.has(id)){clearTimer(id);readyAnswers.add(id);}
      }
      return saved();
    }finally{saving.value=false;}
  }
  async function flushEntries(ids:string[]):Promise<boolean>{
    if(writeBlocked.value)return saved(ids);
    for(const id of ids){clearTimer(id);const e=entries[id];if(e&&e.revision!==e.savedRevision)readyAnswers.add(id);}
    startQueue();
    while(queue){await queue;if(!sameOwner()||writeBlocked.value)break;startQueue();}
    return saved(ids);
  }
  function flush(target?:string){return flushEntries(target?[target]:Object.keys(entries));}
  function saveRecoveredAnswers(){if(canSaveRecovered.value)return flushEntries(recoveredReady.value);}
  async function retrySave(id:string){if(!await load()||readOnly.value)return false;const e=entries[id];if(!e||e.conflict)return false;e.unknown=false;e.sent=null;e.error="";stash();return flush(id);}
  async function resolveConflict(id:string,choice:"server"|"mine"){const e=entries[id],server=e?.conflict;if(!e||!server||readOnly.value)return;const own=clone(e.value);e.version=server.version;e.answerId=server.answerId;e.saved=clone(server.answerContent);e.conflict=null;e.unknown=false;e.error="";e.sent=null;e.revision++;if(choice==="server"){e.value=clone(server.answerContent);e.savedRevision=e.revision;restoredAnswers.delete(id);}else{e.value=own;e.savedRevision=e.revision-1;}stash();if(choice==="mine")await flush(id);}
  async function checkResult(){
    if(receipt.value)return true;
    pollAttempt=0;stopPoll();
    if(pendingSubmit.value){
      try{
        const result=await api.receipt(taskId);
        if(!sameOwner())return false;
        acceptReceipt(result);return true;
      }catch(failure){
        if(!sameOwner())return false;
        if(receipt.value)return true;
        if(!(failure instanceof LiveApiError&&failure.code==="NOT_SUBMITTED")){error.value=liveErrorMessage(failure);return false;}
      }
    }
    return load();
  }
  async function sendSubmit(versions:VersionEntry[]){
    const wasUnknown=pendingSubmit.value!==null;
    pendingSubmit.value=clone(versions);stash();submitting.value=true;error.value="";
    try{const result=await api.submit(taskId,versions);if(sameOwner())acceptReceipt(result);}
    catch(failure){
      if(receipt.value)return;
      error.value=liveErrorMessage(failure);
      if(!wasUnknown&&failure instanceof LiveApiError&&failure.status>=400&&failure.status<500){
        pendingSubmit.value=null;stash();
        if(!alive&&rejectedBySession(failure))updateRecovery(owner,taskId,recoverySource,data=>{data.pendingSubmit=null;});
        if(sameOwner())await load();
      }else error.value="提交结果尚未确认，请核对回执。不会自动重发或重新开放答题。";
    }
    finally{submitting.value=false;}
  }
  async function submit() {
    if (readOnly.value || !allAnswered.value) return;
    preparing.value = true;
    try {
      clearTimer();
      if (!(await flush()) || !allAnswered.value) return;
      const current = view.value;
      if (current?.answerStatus !== "draft" || !current.canSubmit || locallyExpired.value) return;
      const versions = questions.value.map(q => ({ paperItemId: q.paperItemId, version: entries[q.paperItemId]!.version }));
      await sendSubmit(versions);
    } finally {
      preparing.value = false;
    }
  }
  async function retrySubmit(){
    const versions=pendingSubmit.value;
    const mayRetry=()=>pendingSubmit.value===versions&&sameOwner()&&!submitting.value&&view.value?.canSubmit&&!locallyExpired.value;
    if(!versions||submitting.value||!sameOwner()||!await checkResult()||!mayRetry())return;
    try{await ElMessageBox.confirm("使用原版本清单重试原交卷。若已提交，服务器返回原回执。","核对并重试原交卷",{confirmButtonText:"重试原交卷",cancelButtonText:"继续核对",closeOnClickModal:false});}catch{return;}
    if(mayRetry())await sendSubmit(versions);
  }
  async function decideLeave(){
    if(receipt.value||session.principalKey!==owner)return true;
    if(submitting.value||preparing.value)return false;
    while(queue){await queue;if(session.principalKey!==owner||receipt.value)return true;}
    if(!dirty.value&&!pendingSubmit.value){retain=false;forgetRecovery(owner,taskId);return true;}
    const choice=await decision.request();
    if(receipt.value)return true;
    if(choice==="cancel")return false;
    if(choice==="save"){
      if(pendingSubmit.value){await checkResult();if(!receipt.value){error.value="原交卷结果仍需核对，未重复交卷。可取消离开，或放弃本页未保存输入；原交卷清单仍会保留。";return false;}return true;}
      if(writeBlocked.value){error.value="当前不能再保存答案，输入仍在本页。可取消离开，或明确放弃未保存修改。";return false;}
      if(!(await flush()))return false;retain=false;forgetRecovery(owner,taskId);return true;
    }
    if(pendingSubmit.value&&view.value)retainRecovery(owner,taskId,{taskStudentId:view.value.taskStudentId,entries:{},pendingSubmit:pendingSubmit.value},generation,recoverySource);
    else forgetRecovery(owner,taskId);
    retain=false;return true;
  }
  function allowLeave(){
    if(session.principalKey!==owner)return Promise.resolve(true);
    if(!exitPromise){leaving.value=true;exitPromise=decideLeave().finally(()=>{exitPromise=null;leaving.value=false;});}
    return exitPromise;
  }
  const unregister=inject(registerExitCheck,undefined)?.(allowLeave);onBeforeRouteLeave(allowLeave);
  const unload=(event:BeforeUnloadEvent)=>{if(dirty.value||pendingSubmit.value){event.preventDefault();event.returnValue="";}};
  if(typeof window!=="undefined")window.addEventListener("beforeunload",unload);
  if(typeof document!=="undefined")document.addEventListener("visibilitychange",watchVisibleSubmission);
  watch(()=>session.scopeEpoch,()=>{
    clearTimer();readyAnswers.clear();
    for(const [id,entry] of Object.entries(entries))if(entry.revision!==entry.savedRevision)restoredAnswers.add(id);
  },{flush:"sync"});
  watch(()=>[session.user?.id,session.scopeEpoch],()=>{if(sameOwner())void load();},{immediate:true});
  watch(() => [canWatchSubmission(), session.scopeEpoch] as const, () => {
    stopSubmissionWatch();
    scheduleSubmissionWatch();
  });
  watch(locallyExpired,expired=>{if(expired){clearTimer();readyAnswers.clear();notice.value=unsavedCount.value?`时间已到。${unsavedCount.value}道修改尚未保存，自动收卷只包含服务器已保存的答案。`:"时间已到，正在核对自动收卷结果。";}});
  onScopeDispose(()=>{decision.settle("cancel");stash();alive=false;sequence++;controller?.abort();clearTimer();readyAnswers.clear();stopPoll();stopSubmissionWatch();unregister?.();if(typeof window!=="undefined")window.removeEventListener("beforeunload",unload);if(typeof document!=="undefined")document.removeEventListener("visibilitychange",watchVisibleSubmission);});
  return{decision,view,receipt,entries,questions,loading,saving,submitting,preparing,leaving,error,notice,dirty,remaining,readOnly,allAnswered,unsavedCount,saveLabel,canSaveRecovered,pendingSubmit,load,update,queueSave,flush,saveRecoveredAnswers,retrySave,resolveConflict,checkResult,submit,retrySubmit,allowLeave};
}
