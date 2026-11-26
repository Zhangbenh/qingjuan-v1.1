import { clone } from "./model";
import type { AnswerValue, StudentAnswer, VersionEntry } from "./types";
export interface AnswerEntry { value: AnswerValue; saved: AnswerValue; version: number; answerId: string | null; revision: number; savedRevision: number; saving: boolean; unknown: boolean; error: string; conflict: StudentAnswer | null; sent: { value: AnswerValue; version: number; revision: number } | null }
export interface Recovery { taskStudentId: string; entries: Record<string,AnswerEntry>; pendingSubmit: VersionEntry[] | null }
// Page-memory only: no IndexedDB, localStorage or sessionStorage, and never authentication material.
const recoveries = new Map<string,{ data: Recovery; source?: symbol }>();
let generation = 0, lastOwner: string | null = null;
const key=(owner:string,task:string)=>`${owner}|${task}`;
export function memoryGeneration(){return generation;}
export function studentIdentity(next:string|null){if(next && next!==lastOwner){recoveries.clear();generation++;lastOwner=next;}}
export function clearStudentMemory(){recoveries.clear();generation++;lastOwner=null;}
export function readRecovery(owner:string,task:string){const value=recoveries.get(key(owner,task));return value?clone(value.data):null;}
export function retainRecovery(owner:string,task:string,value:Recovery,expectedGeneration:number,source?:symbol){if(expectedGeneration===generation)recoveries.set(key(owner,task),{data:clone(value),source});}
// A rejection can arrive after the old page has unmounted. Only correct its own last snapshot.
export function updateRecovery(owner:string,task:string,source:symbol,update:(data:Recovery)=>void){
  const value=recoveries.get(key(owner,task));
  if(value?.source===source)update(value.data);
}
export function forgetRecovery(owner:string,task:string){recoveries.delete(key(owner,task));}
