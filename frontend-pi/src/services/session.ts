import { reactive } from "vue";
import { ApiError,assertAuth,request,studentApi,type AuthState } from "./api";
import { SESSION_CHANNEL } from "../config";
import { IndexedDrafts } from "../platform/drafts";
export const drafts=new IndexedDrafts();
export const session=reactive({user:null as AuthState["user"],csrfToken:null as string|null,verified:false,networkReady:false,checking:false,booted:false,error:"",epoch:0});
export const owner=()=>session.user?`${session.user.id}:student`:null;
let pending:Promise<void>|null=null,authRevision=0,lastChecked=0,authMutating=false,refreshAfterMutation=false;
let channel:BroadcastChannel|null=null;
function clearIdentity(){const old=owner();session.epoch++;session.user=null;session.csrfToken=null;session.verified=false;session.networkReady=false;return old;}
async function invalidate(){authRevision++;const old=clearIdentity();if(old)await drafts.clearOwner(old);}
export async function refreshSession(){
 if(authMutating){refreshAfterMutation=true;return;}if(pending)return pending;session.checking=true;const ticket=++authRevision;
 const op=(async()=>{try{
  const a=await request<AuthState>("/pi/me");assertAuth(a);if(ticket!==authRevision)return;
  const previous=owner(),next=a.user?`${a.user.id}:student`:null;
  if(previous&&previous!==next){clearIdentity();await drafts.clearOwner(previous);if(ticket!==authRevision)return;}
  session.user=a.user;session.csrfToken=a.csrfToken;session.verified=a.authenticated;session.networkReady=true;session.booted=true;session.error="";lastChecked=Date.now();
 }catch(e){if(ticket===authRevision){session.networkReady=false;session.error=e instanceof Error?e.message:"无法确认登录状态。";}}finally{if(ticket===authRevision)session.checking=false;}})();
 pending=op;try{await op;}finally{if(pending===op)pending=null;}
}
export async function login(loginName:string,password:string){
 if(!session.networkReady||!session.csrfToken){await refreshSession();if(!session.networkReady)throw new Error("请联网后再登录。");}
 if(authMutating)throw new Error("请等待当前身份操作完成。");if(pending)await pending;if(authMutating||!session.networkReady||!session.csrfToken)throw new Error("请重新确认登录状态后再登录。");authMutating=true;
 try{const ticket=++authRevision,a=await request<AuthState>("/pi/auth/login",{method:"POST",body:{loginName,password},csrf:session.csrfToken});
 if(ticket!==authRevision)throw new Error("身份操作已变化，请重新核对登录。");assertAuth(a);if(!a.authenticated)throw new Error("登录尚未确认。");
 const previous=owner(),next=`${a.user!.id}:student`;if(previous&&previous!==next){clearIdentity();await drafts.clearOwner(previous);if(ticket!==authRevision)return;}
 session.epoch++;session.user=a.user;session.csrfToken=a.csrfToken;session.verified=true;session.networkReady=true;session.booted=true;session.checking=false;session.error="";lastChecked=Date.now();channel?.postMessage({type:"changed"});
 }catch(e){if(e instanceof ApiError&&e.code==="CSRF_INVALID"){session.networkReady=false;refreshAfterMutation=true;}throw e;}finally{authMutating=false;session.checking=false;if(refreshAfterMutation){refreshAfterMutation=false;void refreshSession();}}
}
export async function logout(){if(authMutating)throw new Error("请等待当前身份操作完成。");if(pending)await pending;authMutating=true;session.networkReady=false;try{const ticket=++authRevision;await request("/pi/auth/logout",{method:"POST",csrf:session.csrfToken});if(ticket!==authRevision)return;await invalidate();session.booted=true;session.error="";channel?.postMessage({type:"logout"});}finally{authMutating=false;session.checking=false;refreshAfterMutation=false;void refreshSession();}}
export const api=studentApi({csrf:()=>session.csrfToken,ready:()=>session.networkReady&&session.verified,epoch:()=>session.epoch,failure:e=>{
 if(authMutating){session.networkReady=false;return;}
 if(e.code==="NETWORK_ERROR"){session.networkReady=false;return;}
 if(e.code==="CSRF_INVALID"){session.networkReady=false;void refreshSession();return;}
 if(["SESSION_REQUIRED","SESSION_EXPIRED","SESSION_REVOKED","ACCOUNT_DISABLED"].includes(e.code)){const clearing=invalidate(),expected=session.epoch;void clearing.finally(()=>{if(session.epoch!==expected)return;session.error="登录已失效，请重新登录。";session.booted=true;session.checking=false;});}
}});
export function startSessionSync(){
 // Renew on actual use, at most once per five minutes. Idle screens do not renew.
 const check=()=>{if(document.visibilityState!=="hidden"&&(!session.networkReady||Date.now()-lastChecked>=300_000))void refreshSession();};
 const reconnect=()=>{if(document.visibilityState!=="hidden")void refreshSession();};
 const offline=()=>{session.networkReady=false;};
 channel=typeof BroadcastChannel==="undefined"?null:new BroadcastChannel(SESSION_CHANNEL);
 if(channel)channel.onmessage=e=>{if(e.data?.type==="logout")void invalidate().then(()=>refreshSession());else if(e.data?.type==="changed"){session.epoch++;session.networkReady=false;authRevision++;const old=pending;if(old)void old.finally(()=>{queueMicrotask(()=>{void refreshSession();});});else void refreshSession();}};
 window.addEventListener("online",reconnect);window.addEventListener("offline",offline);window.addEventListener("focus",reconnect);document.addEventListener("visibilitychange",check);document.addEventListener("pointerdown",check,{passive:true});document.addEventListener("keydown",check);
 const timer=setInterval(()=>{if(!session.booted||!session.networkReady)check();},30_000);void refreshSession();
 return()=>{clearInterval(timer);channel?.close();window.removeEventListener("online",reconnect);window.removeEventListener("offline",offline);window.removeEventListener("focus",reconnect);document.removeEventListener("visibilitychange",check);document.removeEventListener("pointerdown",check);document.removeEventListener("keydown",check);};
}
