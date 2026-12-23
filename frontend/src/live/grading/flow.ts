import { computed, inject, onScopeDispose, ref, shallowRef, watch } from "vue";
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from "vue-router";
import { useLiveSession } from "../session";
import { LiveApiError, StaleSessionError, liveErrorMessage } from "../http";
import { useTaskContext } from "../tasks/detail-flow";
import { registerExitCheck } from "../roster/draft-guard";
import { useUnsavedDecision } from "../../shared/composables/useUnsavedDecision";
import { useGradingApi } from "./api";
import { analysisReturnPath } from "./analysis-return";
import { studentAnalysisReturnPath } from "./student-analysis-return";
import { readReturnTo } from "../navigation/return-to";
import { assertGradeResult, assertQueue, assertSubmission, assertTeacherAnswer, clone, equal, locationFromQuery, mutationMatches, parseScore, queryFromLocation, scopeKey } from "./model";
import { forgetGradingRecovery, gradingGeneration, readGradingRecovery, retainGradingRecovery } from "./memory";
import type { GradingLocation, GradingQueue, Mutation, QuestionQueueItem, QueueFilters, StudentQueueItem, Submission, TeacherAnswer } from "./types";

interface AutosaveIntent {
  answerId: string;
  generation: number;
  revision: number;
}

export function useLiveGrading() {
  const route=useRoute(),router=useRouter(),session=useLiveSession(),context=useTaskContext(),api=useGradingApi();
  const taskId=String(route.params.taskId),owner=session.principalKey??"",actorId=session.user?.id??"",generation=gradingGeneration();
  const workspaceEpoch = session.workspaceEpoch;
  const location=computed(()=>locationFromQuery(route.query)),task=context.task;
  const analysisReturn=computed(()=>analysisReturnPath(taskId,route.query));
  const studentAnalysisReturn=computed(()=>analysisReturn.value?null:studentAnalysisReturnPath(taskId,route.query));
  function navigationQuery(next:GradingLocation){const returnTo=readReturnTo(route.query);return{...queryFromLocation(next),...(analysisReturn.value?{analysisReturn:analysisReturn.value}:{}),...(studentAnalysisReturn.value?{studentAnalysisReturn:studentAnalysisReturn.value}:{}),...(returnTo?{returnTo}:{})};}
  const queue=shallowRef<GradingQueue|null>(null),submission=shallowRef<Submission|null>(null),current=shallowRef<TeacherAnswer|null>(null);
  const scoreInput=ref(""),comment=ref(""),revision=ref(0),savedRevision=ref(0),unknown=shallowRef<Mutation|null>(null),conflict=shallowRef<TeacherAnswer|null>(null);
  const queueLoading=ref(false),detailLoading=ref(false),writing=ref(false),confirming=ref(false),switching=ref(false),error=ref(""),queueError=ref(""),notice=ref("");
  const confirmedLocally=ref(false),restoredDraft=ref(false),decision=useUnsavedDecision(),history=ref<GradingLocation[]>([]);
  const localDirty=computed(()=>revision.value!==savedRevision.value),hasDraft=computed(()=>current.value?.gradingDraft!==null&&!!current.value);
  const saveState=computed(()=>{
    if(writing.value)return "正在保存…";
    if(unknown.value)return "操作结果待核对";
    if(conflict.value)return "评分发生冲突";
    if(localDirty.value)return restoredDraft.value?"已恢复未保存的评分草稿，请点击保存草稿":"评分有修改，等待保存草稿";
    if(hasDraft.value)return "草稿已保存至服务器，尚未确认评分";
    if(confirmedLocally.value)return "正式评分已确认";
    return current.value?.score!==null&&current.value?"已有正式评分":"等待评分";
  });
  const locked=computed(()=>!sameOwner()||detailLoading.value||switching.value||confirming.value||(!!unknown.value&&!writing.value)||(writing.value&&unknown.value?.kind!=="draft")||!!conflict.value);
  const canEdit=computed(()=>!!current.value&&!locked.value);
  let alive=true,readSequence=0,queueSequence=0,writeEpoch=0,draftGeneration=0,internalNavigation=false,lastQuery="",lastQueueKey="",guardFlight:Promise<boolean>|null=null;
  let detailController:AbortController|undefined,queueController:AbortController|undefined,timer:ReturnType<typeof setTimeout>|undefined,writeFlight:Promise<boolean>|null=null;
  let pendingAutosave: AutosaveIntent | null = null;
  function sameWorkspace() {
    return alive && session.principalKey === owner && session.workspaceEpoch === workspaceEpoch && generation === gradingGeneration();
  }
  function sameOwner(){return sameWorkspace()&&session.user?.id===actorId&&!session.checking&&!session.error&&task.value?.taskId===taskId;}
  function cancelAutosave() {
    if (timer !== undefined) clearTimeout(timer);
    timer = undefined;
    pendingAutosave = null;
  }
  function stash(){const a=current.value;if(a)retainGradingRecovery(owner,taskId,a.answerId,{baseline:a,scoreInput:scoreInput.value,comment:comment.value,revision:revision.value,savedRevision:savedRevision.value,unknown:unknown.value},generation);}
  function formFrom(answer:TeacherAnswer){const draft=answer.gradingDraft;scoreInput.value=(draft?draft.score:answer.score)===null?"":String(draft?draft.score:answer.score);comment.value=draft?draft.comment:answer.comment;revision.value=0;savedRevision.value=0;unknown.value=null;conflict.value=null;confirmedLocally.value=false;restoredDraft.value=false;}
  function replaceInSubmission(answer:TeacherAnswer){if(submission.value?.taskStudentId===answer.taskStudentId){submission.value={...submission.value,answers:submission.value.answers.map(a=>a.answerId===answer.answerId?answer:a)};}}
  function hydrate(answer:TeacherAnswer,preserve=false){
    const old=current.value;
    if(preserve&&old?.answerId===answer.answerId){
      if(unknown.value){if(mutationMatches(answer,unknown.value,actorId)){acceptAnswer(answer,unknown.value,draftGeneration);}else if(answer.version>unknown.value.expectedVersion){conflict.value=answer;unknown.value=null;}return;}
      if((localDirty.value||hasDraft.value)&&answer.version!==old.version){conflict.value=answer;return;}
      if(localDirty.value||hasDraft.value)return;
    }
    const retainConfirmed=confirmedLocally.value&&old?.answerId===answer.answerId&&old.version===answer.version;
    current.value=answer;replaceInSubmission(answer);formFrom(answer);confirmedLocally.value=retainConfirmed;
    const recovery=readGradingRecovery(owner,taskId,answer.answerId);
    if(recovery&&(recovery.revision!==recovery.savedRevision||recovery.unknown)){
      scoreInput.value=recovery.scoreInput;comment.value=recovery.comment;revision.value=recovery.revision;savedRevision.value=recovery.savedRevision;unknown.value=recovery.unknown;
      restoredDraft.value=localDirty.value;
      if(recovery.unknown&&mutationMatches(answer,recovery.unknown,actorId))acceptAnswer(answer,recovery.unknown,draftGeneration);
      else if(answer.version!==recovery.baseline.version){if(recovery.unknown&&answer.version===recovery.unknown.expectedVersion){current.value=recovery.baseline;}else{current.value=recovery.baseline;conflict.value=answer;unknown.value=null;}}
    }
    stash();
  }
  function validateScope(loc=location.value){const t=task.value;if(!t||t.taskId!==taskId)return false;if(loc.classId&&!t.classes.some(c=>c.classId===loc.classId))throw new Error("班级不属于本次任务，请重新选择。");if(loc.paperItemId&&!t.questions.some(q=>q.paperItemId===loc.paperItemId))throw new Error("题目不属于本次任务，请重新选择。");return true;}
  function filtersFor(loc:GradingLocation):QueueFilters{return{mode:loc.mode,reviewStatus:loc.reviewStatus,pageSize:loc.pageSize,...(loc.classId?{classId:loc.classId}:{}),...(loc.mode==="question"?{paperItemId:loc.paperItemId}:{}),...(loc.after?{after:loc.after}:loc.cursor?{cursor:loc.cursor}:{})};}
  async function loadQueue(loc=location.value,force=false){
    if(!sameOwner()||!validateScope(loc))return null;
    const filters=filtersFor(loc),key=JSON.stringify(filters);if(!force&&queue.value&&lastQueueKey===key)return queue.value;
    queueController?.abort();const controller=new AbortController();queueController=controller;const ticket=++queueSequence;if(key!==lastQueueKey){queue.value=null;lastQueueKey="";}queueLoading.value=true;queueError.value="";
    try{const result=await api.queue(taskId,filters,controller.signal);assertQueue(result,task.value!,filters);if(ticket!==queueSequence||!sameOwner())return null;queue.value=result;lastQueueKey=key;return result;}
    catch(failure){if(ticket===queueSequence&&!controller.signal.aborted&&!(failure instanceof StaleSessionError))queueError.value=liveErrorMessage(failure);return null;}
    finally{if(ticket===queueSequence)queueLoading.value=false;}
  }
  async function canonical(answer:TeacherAnswer,loc=location.value){const next={...loc,taskStudentId:answer.taskStudentId,paperItemId:answer.paperItemId,answerId:answer.answerId};lastQuery=JSON.stringify(locationFromQuery(queryFromLocation(next)));internalNavigation=true;try{await router.replace({query:navigationQuery(next)});}finally{internalNavigation=false;}}
  async function loadWorkspace(preserve=false,forceQueue=false){
    if(!sameOwner())return;const ticket=++readSequence,startWrite=writeEpoch,loc={...location.value};detailController?.abort();const controller=new AbortController();detailController=controller;detailLoading.value=true;error.value="";if(!preserve){current.value=null;submission.value=null;}
    try{
      validateScope(loc);
      if(loc.mode==="question"&&!loc.paperItemId){const first=task.value!.questions.find(q=>q.questionType==="blank"||q.questionType==="essay")??task.value!.questions[0];if(first){await go({...loc,paperItemId:first.paperItemId},false,true);return;}}
      const result=await loadQueue(loc,forceQueue);if(ticket!==readSequence||!sameOwner()||!result)return;
      let selected:TeacherAnswer|undefined;
      if(loc.mode==="student"){
        const id=loc.taskStudentId??result.items[0]?.taskStudentId;
        if(!id){current.value=null;submission.value=null;return;}
        const read=await api.submission(taskId,id,controller.signal);assertSubmission(read,task.value!,id,loc.classId);
        if(ticket!==readSequence||!sameOwner())return;submission.value=read;
        if(loc.answerId){selected=read.answers.find(a=>a.answerId===loc.answerId);if(!selected||loc.paperItemId&&selected.paperItemId!==loc.paperItemId)throw new Error("作答编号和所选题目不匹配，请重新选择。");}
        else if(loc.paperItemId){selected=read.answers.find(a=>a.paperItemId===loc.paperItemId);if(!selected)throw new Error("找不到所选题目作答。");}
        else selected=loc.reviewStatus==="pending"?read.answers.find(a=>a.score===null)??read.answers[0]:read.answers[0];
      }else{
        const id=loc.answerId??(result.items[0]as QuestionQueueItem|undefined)?.answerId;if(!id){current.value=null;submission.value=null;return;}
        const read=await api.answer(taskId,id,controller.signal);assertTeacherAnswer(read,task.value!,{answerId:id,taskStudentId:loc.taskStudentId,paperItemId:loc.paperItemId,classId:loc.classId});selected=read;submission.value=null;
      }
      if(ticket!==readSequence||startWrite!==writeEpoch||!sameOwner()||!selected)return;
      hydrate(selected,preserve&&current.value?.answerId===selected.answerId);await canonical(current.value!,loc);
    }catch(failure){if(ticket===readSequence&&!controller.signal.aborted&&!(failure instanceof StaleSessionError)){error.value=liveErrorMessage(failure);if(!preserve){current.value=null;submission.value=null;}}}
    finally{if(ticket===readSequence)detailLoading.value=false;}
  }
  async function readCurrent(){const a=current.value;if(!a||!sameOwner())return null;const epoch=writeEpoch,ticket=++readSequence;detailController?.abort();const controller=new AbortController();detailController=controller;detailLoading.value=true;
    try{const result=await api.answer(taskId,a.answerId,controller.signal);assertTeacherAnswer(result,task.value!,{answerId:a.answerId,taskStudentId:a.taskStudentId,paperItemId:a.paperItemId,classId:location.value.classId});if(ticket!==readSequence||epoch!==writeEpoch||!sameOwner()||current.value?.answerId!==a.answerId)return null;return result;}
    catch(failure){if(ticket===readSequence&&!controller.signal.aborted&&!(failure instanceof StaleSessionError))error.value=liveErrorMessage(failure);return null;}
    finally{if(ticket===readSequence)detailLoading.value=false;}
  }
  async function refresh(){if(writeFlight)await writeFlight;await loadQueue(location.value,true);if(current.value){const result=await readCurrent();if(result)hydrate(result,true);}else await loadWorkspace();}
  function edit(field: "score" | "comment", value: string) {
    if (!canEdit.value || !current.value) return;
    if (field === "score") scoreInput.value = value;
    else comment.value = value;
    revision.value++;
    confirmedLocally.value = false;
    error.value = "";
    stash();
    cancelAutosave();
    if (restoredDraft.value) return;
    const intent = { answerId: current.value.answerId, generation: draftGeneration, revision: revision.value };
    pendingAutosave = intent;
    timer = setTimeout(() => {
      timer = undefined;
      void flushAutosave(intent);
    }, 1000);
  }
  function acceptAnswer(answer:TeacherAnswer,mutation:Mutation,epoch:number){
    if(!sameOwner()||current.value?.answerId!==answer.answerId)return;current.value=answer;replaceInSubmission(answer);unknown.value=null;conflict.value=null;
    if(epoch===draftGeneration){if(mutation.kind==="draft"){savedRevision.value=mutation.revision;}else{scoreInput.value=answer.score===null?"":String(answer.score);comment.value=answer.comment;revision.value++;savedRevision.value=revision.value;if(mutation.kind==="confirm")confirmedLocally.value=true;}}
    if(!localDirty.value)restoredDraft.value=false;
    stash();
  }
  async function perform(mutation:Mutation,epoch:number,previousUnknown:Mutation|null=null){
    const a=current.value;if(!a||a.answerId!==mutation.answerId||!sameOwner())return false;
    writing.value=true;writeEpoch++;error.value="";unknown.value=mutation;stash();
    try{
      const body={score:mutation.score,comment:mutation.comment,expectedVersion:mutation.expectedVersion};const result=mutation.kind==="draft"?await api.draft(taskId,a.answerId,body):mutation.kind==="discard"?await api.discard(taskId,a.answerId,mutation.expectedVersion):await api.confirm(taskId,a.answerId,body);
      assertGradeResult(result,task.value!,mutation,actorId);if(!sameOwner())return false;acceptAnswer(result.answer,mutation,epoch);notice.value=mutation.kind==="draft"?"评分草稿已保存，正式得分未改变。":mutation.kind==="discard"?"本题草稿已放弃，正式评分保留。":"正式评分已确认。";return true;
    }catch(failure){
      if(!sameOwner()){
        // The request layer invalidates the session before an authentication rejection gets here.
        // Keep the unsaved input, but discard only the operation definitively refused by the server.
        if(unknown.value===mutation&&failure instanceof LiveApiError&&["SESSION_EXPIRED","SESSION_REQUIRED","CSRF_INVALID"].includes(failure.code)){
          unknown.value=previousUnknown;stash();
        }
        return false;
      }
      error.value=liveErrorMessage(failure);
      if(failure instanceof LiveApiError&&failure.status>=400&&failure.status<500){unknown.value=null;if(failure.code==="VERSION_CONFLICT"){const server=await readCurrent();if(server)conflict.value=server;}}
      else error.value="操作结果尚未确认，输入保留。请先读取本题核对，不会自动重发。";
      stash();return false;
    }finally{writing.value=false;}
  }
  async function serial(action:()=>Promise<boolean>){while(writeFlight){const ok=await writeFlight;if(!ok&&unknown.value)return false;}const operation=action();writeFlight=operation;try{return await operation;}finally{if(writeFlight===operation)writeFlight=null;}}
  function input(required=false){const a=current.value;if(!a)throw new Error("请先读取作答。");if(Array.from(comment.value).length>10000)throw new Error("评语不能超过10000个字符。");return{score:parseScore(scoreInput.value,a.fullScore,required),comment:comment.value};}
  async function writeDraft(epoch: number) {
    const answer = current.value;
    if (!sameOwner() || !answer || unknown.value || conflict.value || epoch !== draftGeneration) return false;
    if (!localDirty.value) return true;
    try {
      return perform({
        kind: "draft", answerId: answer.answerId, taskStudentId: answer.taskStudentId, paperItemId: answer.paperItemId,
        expectedVersion: answer.version, revision: revision.value, ...input(),
      }, epoch);
    } catch (failure) {
      error.value = liveErrorMessage(failure);
      return false;
    }
  }
  async function saveDraft() {
    cancelAutosave();
    const epoch = draftGeneration;
    return serial(() => writeDraft(epoch));
  }
  async function flushAutosave(intent: AutosaveIntent) {
    await serial(async () => {
      if (pendingAutosave !== intent) return false;
      if (!sameWorkspace() || current.value?.answerId !== intent.answerId || draftGeneration !== intent.generation
        || revision.value !== intent.revision || !localDirty.value || unknown.value || conflict.value || switching.value || confirming.value) {
        cancelAutosave();
        return false;
      }
      // An expired timer can wait for verification, but only while no write has been sent.
      if (session.checking || session.error) return false;
      cancelAutosave();
      return writeDraft(intent.generation);
    });
    if (pendingAutosave === intent && (unknown.value || conflict.value)) cancelAutosave();
  }
  async function checkUnknown(){if(writeFlight)await writeFlight;const mutation=unknown.value,result=await readCurrent();if(!result)return false;if(mutation){if(mutationMatches(result,mutation,actorId)){acceptAnswer(result,mutation,draftGeneration);notice.value="已核对服务器上的操作结果，没有重复写入。";if(mutation.kind==="confirm")await refreshCounts();return true;}if(result.version>mutation.expectedVersion){unknown.value=null;conflict.value=result;error.value="服务器已有不同评分，请对照后选择。";}else error.value="服务器暂未反映原操作，仍不能证明请求已结束。请继续核对；放弃草稿会另行建立版本保护。";stash();return false;}hydrate(result,true);return !conflict.value;}
  async function discardDraft(){
    cancelAutosave();draftGeneration++;const epoch=draftGeneration;while(writeFlight)await writeFlight;
    if(!sameOwner()||!current.value)return false;
    let originalUnknown:Mutation|null=null;
    if(conflict.value){error.value="请先对照服务器评分，明确选择采用服务器内容或保留本页内容，再放弃草稿。";return false;}
    if(unknown.value){const mutation=unknown.value,result=await readCurrent();if(!result)return false;if(mutationMatches(result,mutation,actorId)){acceptAnswer(result,mutation,epoch);if(mutation.kind==="discard")return true;}else if(result.version!==mutation.expectedVersion){unknown.value=null;conflict.value=result;error.value="服务器已有不同评分，请对照后选择，不能直接清除另一页面的草稿。";stash();return false;}else originalUnknown=clone(mutation);/* Same version: A45 uses the original token as a fence, never a rebased token. */}
    return serial(async()=>{const a=current.value!;const ok=await perform({kind:"discard",answerId:a.answerId,taskStudentId:a.taskStudentId,paperItemId:a.paperItemId,expectedVersion:a.version,revision:revision.value,score:null,comment:""},epoch,originalUnknown);if(!ok&&originalUnknown&&!unknown.value&&!conflict.value&&sameOwner()){unknown.value=originalUnknown;error.value="放弃草稿未建立版本保护，原操作仍待核对。输入保留，不会自动重发。";stash();}return ok;});
  }
  async function refreshCounts(){const result=await loadQueue(location.value,true);await context.load();if(!result){queueError.value="评分已确认，队列刷新失败。请只刷新队列，不要重复评分。";return false;}return true;}
  async function confirmGrade(next=false){
    if(confirming.value||!sameOwner()||!current.value||unknown.value||conflict.value)return;confirming.value=true;
    try{
      cancelAutosave();if(!(await saveDraft()))return;if(!sameOwner()||unknown.value||conflict.value||!current.value)return;
      if(!(confirmedLocally.value&&!localDirty.value&&!hasDraft.value)){
        let fields;try{fields=input(true);}catch(failure){error.value=liveErrorMessage(failure);return;}
        const a=current.value,epoch=draftGeneration;const ok=await serial(()=>perform({kind:"confirm",answerId:a.answerId,taskStudentId:a.taskStudentId,paperItemId:a.paperItemId,expectedVersion:a.version,revision:revision.value,...fields},epoch));if(!ok)return;draftGeneration++;cancelAutosave();
      }
      const fresh=await refreshCounts();if(next&&fresh)await advance();
    }finally{confirming.value=false;}
  }
  async function useServer(){const value=conflict.value;if(!value||!sameOwner())return;cancelAutosave();draftGeneration++;current.value=value;replaceInSubmission(value);formFrom(value);forgetGradingRecovery(owner,taskId,value.answerId);stash();error.value="";}
  async function keepMine(){const value=conflict.value;if(!value||!sameOwner())return;const score=scoreInput.value,message=comment.value;cancelAutosave();draftGeneration++;current.value=value;replaceInSubmission(value);formFrom(value);scoreInput.value=score;comment.value=message;revision.value++;stash();await saveDraft();}
  async function guard(){
    if(!current.value||!localDirty.value&&!hasDraft.value&&!unknown.value&&!conflict.value)return true;
    const choice=await decision.request();if(!sameWorkspace())return true;if(choice==="cancel")return false;
    if(choice==="discard")return discardDraft();
    if(unknown.value&&!(await checkUnknown()))return false;if(conflict.value)return false;return saveDraft();
  }
  function allowSwitch(){
    if(!sameWorkspace())return Promise.resolve(true);
    if(!guardFlight)guardFlight=guard().finally(()=>{guardFlight=null;});
    return guardFlight;
  }
  async function go(next:GradingLocation,recordHistory=true,skipGuard=false){
    if(!sameOwner()||!skipGuard&&!(await allowSwitch()))return false;const previous={...location.value};if(scopeKey(previous)!==scopeKey(next))history.value=[];else if(recordHistory&&current.value)history.value.push({...previous,taskStudentId:current.value.taskStudentId,paperItemId:current.value.paperItemId,answerId:current.value.answerId});
    switching.value=true;cancelAutosave();draftGeneration++;lastQuery=JSON.stringify(locationFromQuery(queryFromLocation(next)));internalNavigation=true;
    try{await router.push({query:navigationQuery(next)});internalNavigation=false;await loadWorkspace();return true;}catch(failure){error.value=`切换未完成：${liveErrorMessage(failure)}。当前评分保留。`;return false;}finally{internalNavigation=false;switching.value=false;}
  }
  async function returnToAnalysis(){const target=analysisReturn.value;if(!target||!sameOwner()||writing.value||confirming.value||switching.value)return;try{await router.push(target);}catch(failure){error.value=`返回分析未完成：${liveErrorMessage(failure)}。当前评分保留。`;}}
  async function returnToStudentAnalysis(){const target=studentAnalysisReturn.value;if(!target||!sameOwner()||writing.value||confirming.value||switching.value)return;try{await router.push(target);}catch(failure){error.value=`返回学生分析未完成：${liveErrorMessage(failure)}。当前评分保留。`;}}
  async function selectStudent(row:StudentQueueItem){await go({...location.value,taskStudentId:row.taskStudentId,answerId:undefined,...(location.value.mode==="student"?{paperItemId:undefined}:{})});}
  async function selectAnswer(row:TeacherAnswer|QuestionQueueItem){await go({...location.value,taskStudentId:row.taskStudentId,paperItemId:row.paperItemId,answerId:row.answerId});}
  async function changeContext(changes:Partial<GradingLocation>){await go({...location.value,...changes,cursor:undefined,after:undefined,taskStudentId:undefined,answerId:undefined,...((changes.mode??location.value.mode)==="student"?{paperItemId:undefined}:{})},false);}
  async function loadMore(){if(queue.value?.nextCursor)await go({...location.value,cursor:queue.value.nextCursor,after:undefined,taskStudentId:undefined,answerId:undefined,...(location.value.mode==="student"?{paperItemId:undefined}:{})});}
  async function previous(){const target=history.value.at(-1);if(!target||!(await allowSwitch()))return;history.value.pop();await go(target,false,true);}
  async function advance(){
    const a=current.value;if(!a||!sameOwner())return;const position=JSON.stringify(location.value),sequence=readSequence,epoch=writeEpoch;
    const stillCurrent=()=>sameOwner()&&current.value?.answerId===a.answerId&&JSON.stringify(location.value)===position&&sequence===readSequence&&epoch===writeEpoch;
    if(location.value.mode==="student"){
      try{const fresh=await api.submission(taskId,a.taskStudentId);assertSubmission(fresh,task.value!,a.taskStudentId,location.value.classId);if(!stillCurrent())return;submission.value=fresh;
        const candidates=location.value.reviewStatus==="pending"?fresh.answers.filter(x=>x.score===null):location.value.reviewStatus==="graded"?fresh.answers.filter(x=>x.score!==null):fresh.answers;
        const target=candidates.find(x=>x.order>a.order)??(location.value.reviewStatus==="pending"?candidates[0]:undefined);if(target){await selectAnswer(target);return;}
      }catch(failure){if(!stillCurrent())return;error.value=`评分已确认，下一份读取失败：${liveErrorMessage(failure)}。请重读，不会重复评分。`;return;}
    }
    let loc:GradingLocation={...location.value,after:location.value.mode==="student"?a.taskStudentId:a.answerId,cursor:undefined,taskStudentId:undefined,answerId:undefined,...(location.value.mode==="student"?{paperItemId:undefined}:{})};
    let remaining=await loadQueue(loc,true);if(!remaining||!stillCurrent())return;
    if(!remaining.items.length&&loc.reviewStatus==="pending"&&remaining.counts.pendingAnswers>0){loc={...loc,after:undefined};remaining=await loadQueue(loc,true);}
    if(!stillCurrent())return;if(remaining?.items.length)await go(loc,true,true);else notice.value="已到当前队列末尾，没有跳过剩余待阅项。可返回上一份或调整筛选。";
  }
  const unregister=inject(registerExitCheck,undefined)?.(allowSwitch);
  onBeforeRouteLeave(allowSwitch);onBeforeRouteUpdate(()=>internalNavigation||allowSwitch());
  watch(()=>JSON.stringify(location.value),key=>{if(key===lastQuery)return;lastQuery=key;void loadWorkspace();},{immediate:true});
  watch(()=>session.scopeEpoch,()=>{if(sameOwner())void refresh();});
  watch(
    () => [session.checking, session.error, session.principalKey, session.workspaceEpoch],
    () => {
      if (!sameWorkspace()) {
        cancelAutosave();
        return;
      }
      if (pendingAutosave && timer === undefined && sameOwner()) void flushAutosave(pendingAutosave);
    },
  );
  const unload=(event:BeforeUnloadEvent)=>{if(localDirty.value||unknown.value){event.preventDefault();event.returnValue="";}};if(typeof window!=="undefined")window.addEventListener("beforeunload",unload);
  onScopeDispose(()=>{stash();alive=false;readSequence++;queueSequence++;draftGeneration++;detailController?.abort();queueController?.abort();cancelAutosave();unregister?.();decision.settle("cancel");if(typeof window!=="undefined")window.removeEventListener("beforeunload",unload);});
  return{task,location,analysisReturn,returnToAnalysis,studentAnalysisReturn,returnToStudentAnalysis,queue,submission,current,scoreInput,comment,localDirty,hasDraft,saveState,queueLoading,detailLoading,writing,confirming,switching,unknown,conflict,locked,canEdit,error,queueError,notice,decision,history,edit,saveDraft,discardDraft,checkUnknown,confirmGrade,useServer,keepMine,refresh,selectStudent,selectAnswer,changeContext,loadMore,previous,advance,allowSwitch};
}
