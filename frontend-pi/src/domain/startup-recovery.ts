import type { Recovery,StudentView } from "./types";
import { answerEqual,assertRecovery,assertView } from "./model";
export class StartupRecoveryGate{
 private taken=false;
 observeAuthenticatedRoute(path:string){if(!['/','/tasks','/login'].includes(path))this.taken=true;}
 claim(){if(this.taken)return false;this.taken=true;return true;}
}
export const startupRecovery=new StartupRecoveryGate();
/** A single known draft only; ambiguous or unknown outcomes stay on recovery cards. */
export function autoResumeTask(owner:string,records:Recovery[],views:Map<string,StudentView>):string|null{
 if(records.length!==1)return null;const r=records[0]!,v=views.get(r.taskId);if(!v)return null;
 try{assertView(v,r.taskId);assertRecovery(r,owner,v);}catch{return null;}
 if(v.answerStatus!=="draft"||!v.canSave||v.readOnly||v.availability!=="active"||v.taskStatus!=="open"||r.pendingSubmit||Object.values(r.entries).some(e=>e.sentUnknown||e.conflict))return null;
 if(v.effectiveDeadlineAt&&Date.parse(v.serverNow)>=Date.parse(v.effectiveDeadlineAt))return null;
 // Persisted conflicts are re-derived, never trusted as stale server snapshots.
 for(const [item,e] of Object.entries(r.entries)){
  if(e.localRevision===e.savedRevision)continue;
  const q=v.questions.find(q=>q.paperItemId===item),a=v.answers.find(a=>a.paperItemId===item);
  if(!q||!a)return null;
  if(!answerEqual(q,a.answerContent,e.value)&&!(a.version===e.baseVersion&&answerEqual(q,a.answerContent,e.saved)))return null;
 }
 return r.taskId;
}
