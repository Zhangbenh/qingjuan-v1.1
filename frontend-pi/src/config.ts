/** Build-time, same-origin API boundary. URL parameters never control credentials. */
export const API_BASE=import.meta.env?.VITE_API_BASE||"/qingjuan/api/v1";
if(!/^\/[A-Za-z0-9_\/-]+$/.test(API_BASE)||API_BASE.startsWith("//"))throw new Error("API必须使用构建时配置的同源路径。");
export const clientNamespace=(apiBase:string)=>encodeURIComponent(apiBase);
export const CLIENT_NAMESPACE=clientNamespace(API_BASE);
export const DRAFT_DB_NAME=`qingjuan-pi-drafts-v1:${CLIENT_NAMESPACE}`;
export const SESSION_CHANNEL=`qingjuan-pi-session:${CLIENT_NAMESPACE}`;
export const DEVICE_LOGIN_KEY=`qingjuan-pi-defaultLoginName:${CLIENT_NAMESPACE}`;
