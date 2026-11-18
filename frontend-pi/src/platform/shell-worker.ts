/** Only a build-generated public program allowlist. No runtime response caching. */
export function shellWorker(base:string,assets:string[],version:string){const prefix="qingjuan-pi-shell:"+encodeURIComponent(base)+":";return `
const BASE=${JSON.stringify(base)}, PREFIX=${JSON.stringify(prefix)}, CACHE=${JSON.stringify(prefix+version)};
const SHELL=BASE+'index.html', FILES=[SHELL,...${JSON.stringify(assets)}.map(p=>BASE+p)];
self.addEventListener('install',e=>e.waitUntil(caches.open(CACHE).then(c=>c.addAll(FILES))));
self.addEventListener('activate',e=>e.waitUntil(Promise.all([caches.keys().then(ks=>Promise.all(ks.filter(k=>k.startsWith(PREFIX)&&k!==CACHE).map(k=>caches.delete(k)))),self.clients.claim()])));
self.addEventListener('fetch',e=>{
 const r=e.request,u=new URL(r.url);
 if(r.method!=='GET'||u.origin!==self.location.origin||r.headers.has('X-Qingjuan-Client')||u.pathname.startsWith('/qingjuan/api/')||u.search)return;
 if(r.mode==='navigate'&&u.pathname.startsWith(BASE)){e.respondWith(fetch(r).catch(()=>caches.open(CACHE).then(c=>c.match(SHELL))));return;}
 if(FILES.includes(u.pathname)){e.respondWith(caches.open(CACHE).then(async c=>(await c.match(u.pathname))||fetch(r)));}
});
`;}
