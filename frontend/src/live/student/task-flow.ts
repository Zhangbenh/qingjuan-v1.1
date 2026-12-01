import { onScopeDispose, ref, shallowRef, watch } from "vue";
import { useLiveSession } from "../session";
import { StaleSessionError, liveErrorMessage } from "../http";
import { useTaskClock } from "../tasks/timing";
import { useStudentApi } from "./api";
import { assertReceiptResult, assertView } from "./model";
import type { ReceiptResult, StudentView } from "./types";
export function useStudentTask(taskId:string,receiptOnly=false){
  const session=useLiveSession(),api=useStudentApi(),owner=session.principalKey;
  const view=shallowRef<StudentView|null>(null),receiptResult=shallowRef<ReceiptResult|null>(null),loading=ref(false),starting=ref(false),error=ref("");
  let alive=true,sequence=0,controller:AbortController|undefined;
  const clock=useTaskClock(()=>view.value&&view.value.answerStatus!=="submitted"?[view.value.opensAt,view.value.closesAt,view.value.effectiveDeadlineAt].filter((v):v is string=>v!==null):[],load);
  function sameOwner(){return alive&&session.principalKey===owner&&!session.checking&&!session.error;}
  async function load() {
    if (!sameOwner()) return;
    controller?.abort();
    const abort = new AbortController();
    controller = abort;
    const ticket = ++sequence;
    loading.value = true;
    error.value = "";
    try {
      if (receiptOnly) {
        const result = await api.receiptResult(taskId, abort.signal);
        assertReceiptResult(result, taskId);
        if (sameOwner() && ticket === sequence) receiptResult.value = result;
      } else {
        const result = await api.get(taskId, abort.signal);
        assertView(result, taskId);
        if (sameOwner() && ticket === sequence) {
          view.value = result;
          clock.sync(result.serverNow);
        }
      }
    } catch (failure) {
      if (ticket === sequence && !abort.signal.aborted && !(failure instanceof StaleSessionError)) error.value = liveErrorMessage(failure);
    } finally {
      if (ticket === sequence) loading.value = false;
    }
  }
  async function start(){if(starting.value||!view.value?.canStart||!sameOwner())return null;starting.value=true;error.value="";try{const result=await api.start(taskId);assertView(result,taskId);if(!sameOwner())return null;view.value=result;clock.sync(result.serverNow);return result;}catch(failure){error.value=`开始结果需核对：${liveErrorMessage(failure)} 请重新读取任务，计时由服务器固定，不会刷新重置。`;return null;}finally{starting.value=false;}}
  watch(()=>[session.user?.id,session.scopeEpoch],()=>{if(sameOwner())void load();},{immediate:true});
  onScopeDispose(()=>{alive=false;sequence++;controller?.abort();});
  return{view,receiptResult,loading,starting,error,load,start};
}
