import type { AnswerValue,Receipt,SavedAnswer,StudentApi,StudentView,VersionEntry } from "../domain/types";
import { API_BASE } from "../config";
export { API_BASE } from "../config";
export class ApiError extends Error{constructor(readonly status:number,readonly code:string,message:string){super(message);}}
export class NotSentError extends Error{}
export interface AuthState{authenticated:boolean;user:{id:string;name:string;loginName:string;role:"student";currentClass:{id:string;name:string}|null}|null;csrfToken:string;serverTime:string;session:{policy:"pi_remembered";authenticatedAt:string;lastSeenAt:string;idleExpiresAt:null;absoluteExpiresAt:null}|null}
export interface SessionAccess{csrf():string|null;ready():boolean;epoch():number;failure(error:ApiError):void}
export async function request<T>(path:string,options:{method?:string;body?:unknown;csrf?:string|null;signal?:AbortSignal;blob?:boolean}={}):Promise<T>{
 const headers=new Headers({Accept:options.blob?"image/png,image/jpeg,image/webp":"application/json","X-Qingjuan-Client":"pi"});
 if(options.body!==undefined)headers.set("Content-Type","application/json");if(options.csrf)headers.set("X-CSRF-Token",options.csrf);
 let response:Response;try{response=await fetch(API_BASE+path,{method:options.method??"GET",headers,credentials:"same-origin",cache:"no-store",signal:options.signal,...(options.body!==undefined?{body:JSON.stringify(options.body)}:{})});}catch(e){if(options.signal?.aborted)throw e;throw new ApiError(0,"NETWORK_ERROR","暂时无法连接服务器，请联网后重新核对操作结果。");}
 if(response.ok&&options.blob){const type=response.headers.get("Content-Type")?.split(";")[0];if(!type||!["image/png","image/jpeg","image/webp"].includes(type))throw new ApiError(response.status,"INVALID_RESPONSE","图片格式不正确，请重新读取。");const b=await response.blob();if(!b.size)throw new ApiError(response.status,"INVALID_RESPONSE","图片为空。");return b as T;}
 let data:any;try{data=await response.json();}catch{throw new ApiError(response.status,"INVALID_RESPONSE","服务器回执无法识别，请核对操作结果。");}
 if(!response.ok)throw new ApiError(response.status,data?.error?.code??"INVALID_RESPONSE",data?.error?.message??"操作未完成，请重新核对。");return data as T;
}
export function assertAuth(a:AuthState){if(!a||typeof a.authenticated!=="boolean"||typeof a.csrfToken!=="string"||!a.csrfToken||!Number.isFinite(Date.parse(a.serverTime))|| (a.authenticated? !a.user||a.user.role!=="student"||typeof a.user.id!=="string"||a.session?.policy!=="pi_remembered"||a.session.idleExpiresAt!==null||a.session.absoluteExpiresAt!==null:a.user!==null||a.session!==null))throw new ApiError(200,"INVALID_RESPONSE","学生身份响应不完整，请重新核对。");}
export function studentApi(session:SessionAccess):StudentApi&{list(page:number):Promise<unknown>;start(id:string):Promise<StudentView>;image(id:string,signal?:AbortSignal):Promise<Blob>}{
 async function call<T>(path:string,method="GET",body?:unknown,blob=false,signal?:AbortSignal){if(!session.ready())throw new NotSentError("联网确认登录后才能向服务器保存。");const epoch=session.epoch();try{const result=await request<T>(path,{method,body,blob,signal,...(method!=="GET"?{csrf:session.csrf()}: {})});if(epoch!==session.epoch())throw new ApiError(0,"STALE_SESSION","身份已变化，旧请求结果已忽略。");return result;}catch(e){if(e instanceof ApiError&&epoch===session.epoch())session.failure(e);throw e;}}
 const task=(id:string)=>`/student/tasks/${encodeURIComponent(id)}`;
 return{list:page=>call(`/student/tasks?page=${page}&pageSize=20`),get:id=>call<StudentView>(task(id)),start:id=>call<StudentView>(`${task(id)}/start`,"POST"),save:(id,item,value:AnswerValue,version)=>call<SavedAnswer>(`${task(id)}/answers/${encodeURIComponent(item)}`,"PUT",{answerContent:value,expectedVersion:version}),submit:(id,versions:VersionEntry[])=>call<Receipt>(`${task(id)}/submit`,"POST",{answerVersions:versions}),receipt:id=>call<Receipt>(`${task(id)}/receipt`),image:(id,signal)=>call<Blob>(`/media/${encodeURIComponent(id)}/content`,"GET",undefined,true,signal)};
}
