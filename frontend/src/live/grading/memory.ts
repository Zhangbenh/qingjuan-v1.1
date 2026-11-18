import { clone } from "./model";
import type { Mutation, TeacherAnswer } from "./types";
export interface GradingRecovery { baseline: TeacherAnswer; scoreInput: string; comment: string; revision: number; savedRevision: number; unknown: Mutation | null }
const records=new Map<string,GradingRecovery>();let generation=0,lastOwner:string|null=null;
const key=(owner:string,task:string,answer:string)=>`${owner}|${task}|${answer}`;
export function gradingGeneration(){return generation;}
export function gradingIdentity(next:string|null){if(next&&next!==lastOwner){records.clear();generation++;lastOwner=next;}}
export function clearGradingMemory(){records.clear();generation++;lastOwner=null;}
export function readGradingRecovery(owner:string,task:string,answer:string){const value=records.get(key(owner,task,answer));return value?clone(value):null;}
export function retainGradingRecovery(owner:string,task:string,answer:string,value:GradingRecovery,expectedGeneration:number){if(expectedGeneration===generation)records.set(key(owner,task,answer),clone(value));}
export function forgetGradingRecovery(owner:string,task:string,answer:string){records.delete(key(owner,task,answer));}
