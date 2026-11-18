import { defineConfig } from "vitest/config";
import vue from "@vitejs/plugin-vue";
import { createHash } from "node:crypto";
import { shellWorker } from "./src/platform/shell-worker";
let publicBase="/qingjuan/pi/";
export default defineConfig({
  base:publicBase,plugins:[vue(),{name:"pi-public-shell",apply:"build",configResolved(config){publicBase=config.base;},generateBundle(_options,bundle){
    const paths=Object.keys(bundle).filter(p=>/\.(js|css|woff2?)$/.test(p)).sort();
    const version=createHash("sha256").update(paths.join("|")).digest("hex").slice(0,16);
    this.emitFile({type:"asset",fileName:"sw.js",source:shellWorker(publicBase,paths,version)});
  }}],
  server:{host:"127.0.0.1",port:5186,strictPort:true,proxy:{"/qingjuan/api/v1":{target:process.env.QINGJUAN_BACKEND_URL||"http://127.0.0.1:8000",rewrite:p=>p.replace(/^\/qingjuan/,""),changeOrigin:false}}},
  preview:{host:"127.0.0.1",port:5186,strictPort:true},test:{include:["tests/**/*.test.ts"],environment:"node"}
});
