import { CLIENT_NAMESPACE,DRAFT_DB_NAME } from "../config";
import type { DraftRepository,Recovery } from "../domain/types";
export class StaleDraftError extends Error{constructor(){super("本机草稿已清理，旧页面不能再保存。");}}
const key=(owner:string,task:string,assignment:string)=>JSON.stringify([owner,task,assignment]);
function request<T>(r:IDBRequest<T>):Promise<T>{return new Promise((resolve,reject)=>{r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error);});}
function done(tx:IDBTransaction){return new Promise<void>((resolve,reject)=>{tx.oncomplete=()=>resolve();tx.onerror=()=>reject(tx.error);tx.onabort=()=>reject(tx.error??new Error("本机保存被中止"));});}
export class IndexedDrafts implements DraftRepository{
 private db:Promise<IDBDatabase>;private tail:Promise<unknown>=Promise.resolve();
 constructor(name=DRAFT_DB_NAME){
  this.db=new Promise((resolve,reject)=>{const r=indexedDB.open(name,1);r.onupgradeneeded=()=>{const s=r.result.createObjectStore("drafts",{keyPath:"key"});s.createIndex("owner","owner");r.result.createObjectStore("epochs");};r.onsuccess=()=>{r.result.onversionchange=()=>r.result.close();resolve(r.result);};r.onerror=()=>reject(r.error);r.onblocked=()=>reject(new Error("本机保存正被旧页面占用，请关闭旧页面重试。"));});
 }
 private serial<T>(run:()=>Promise<T>){const p=this.tail.then(run,run);this.tail=p.catch(()=>{});return p;}
 async epoch(owner:string){const db=await this.db,tx=db.transaction("epochs","readonly"),end=done(tx);const n=await request(tx.objectStore("epochs").get(owner));await end;return typeof n==="number"?n:0;}
 async read(owner:string,task:string,assignment:string){await this.tail;const db=await this.db,tx=db.transaction("drafts","readonly"),end=done(tx);const r=await request(tx.objectStore("drafts").get(key(owner,task,assignment)));await end;return r?.record??null;}
 async list(owner:string){await this.tail;const db=await this.db,tx=db.transaction("drafts","readonly"),end=done(tx);const rs=await request(tx.objectStore("drafts").index("owner").getAll(owner));await end;return rs.map(x=>x.record as Recovery).sort((a,b)=>b.updatedAt-a.updatedAt);}
 private mutate(owner:string,epoch:number,change:(store:IDBObjectStore)=>void){return this.serial(async()=>{const db=await this.db,tx=db.transaction(["drafts","epochs"],"readwrite"),end=done(tx);let stale=false;const r=tx.objectStore("epochs").get(owner);r.onsuccess=()=>{if((r.result??0)!==epoch){stale=true;return;}change(tx.objectStore("drafts"));};await end;if(stale)throw new StaleDraftError();});}
 write(record:Recovery,epoch:number){const snapshot=structuredClone(record);return this.mutate(record.owner,epoch,s=>s.put({key:key(record.owner,record.taskId,record.taskStudentId),owner:record.owner,record:snapshot}));}
 remove(owner:string,task:string,assignment:string,epoch:number){return this.mutate(owner,epoch,s=>s.delete(key(owner,task,assignment)));}
 clearOwner(owner:string){return this.serial(async()=>{const db=await this.db,tx=db.transaction(["drafts","epochs"],"readwrite"),end=done(tx);const epochs=tx.objectStore("epochs"),r=epochs.get(owner);r.onsuccess=()=>epochs.put((r.result??0)+1,owner);const cursor=tx.objectStore("drafts").index("owner").openCursor(IDBKeyRange.only(owner));cursor.onsuccess=()=>{if(cursor.result){cursor.result.delete();cursor.result.continue();}};await end;});}
 async close(){await this.tail;(await this.db).close();}
}
export interface EditorLease{acquire(name:string):Promise<boolean>;release():void}
export class WebEditorLease implements EditorLease{
 private end:(()=>void)|null=null;
 async acquire(name:string){if(!navigator.locks)throw new Error("当前浏览器缺少安全作答支持，请更新Chromium。");return new Promise<boolean>((resolve,reject)=>{void navigator.locks.request(`qingjuan-pi-editor:${CLIENT_NAMESPACE}:${name}`,{ifAvailable:true},async lock=>{if(!lock){resolve(false);return;}const hold=new Promise<void>(r=>{this.end=r;});resolve(true);await hold;}).catch(reject);});}
 release(){this.end?.();this.end=null;}
}
