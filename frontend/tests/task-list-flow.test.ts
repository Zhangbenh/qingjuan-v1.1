import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { effectScope, nextTick, reactive, type EffectScope } from "vue";
const ctx = vi.hoisted(() => ({ route:{} as any,session:{} as any,api:{} as any,replace:vi.fn() }));
vi.mock("vue-router",()=>({useRoute:()=>ctx.route,useRouter:()=>({replace:ctx.replace})}));
vi.mock("../src/live/session",()=>({useLiveSession:()=>ctx.session}));
vi.mock("../src/live/tasks/api",()=>({useTaskApi:()=>ctx.api}));
import { useTaskList } from "../src/live/tasks/list-flow";
import { task, time } from "./task-support";
let scope: EffectScope;
beforeEach(()=>{vi.spyOn(console,"warn").mockImplementation(()=>{});ctx.route=reactive({query:{},fullPath:"/live/teacher/tasks"});ctx.session=reactive({user:{id:"teacher"},checking:false,error:"",scopeEpoch:1});ctx.api={list:vi.fn().mockResolvedValue({serverNow:"2026-11-11T01:00:00Z",items:[],page:1,pageSize:20,total:0})};ctx.replace.mockReset().mockResolvedValue(undefined);scope=effectScope();});
afterEach(()=>{scope.stop();vi.restoreAllMocks();});
it("任务学年查询拒绝非连续年份，不悄悄省略条件读取全列表",async()=>{
  const flow=scope.run(useTaskList)!;await Promise.resolve();await nextTick();const reads=ctx.api.list.mock.calls.length;
  flow.form.schoolYear="2026-2028";await flow.search();expect(flow.error.value).toContain("连续");expect(ctx.replace).not.toHaveBeenCalled();expect(ctx.api.list).toHaveBeenCalledTimes(reads);
  flow.form.schoolYear="2026-2027";await flow.search();expect(ctx.replace).toHaveBeenCalledWith({query:expect.objectContaining({schoolYear:"2026-2027"})});
});
it("任务时钟校准读取保留当前列表与尚未提交的筛选输入",async()=>{
  ctx.api.list.mockResolvedValue({serverNow:time,items:[task()],page:1,pageSize:20,total:1});
  const flow=scope.run(useTaskList)!;await Promise.resolve();await nextTick();const original=flow.data.value;
  flow.form.keyword="尚未查询的输入";let resolve!:(value:unknown)=>void;ctx.api.list.mockImplementationOnce(()=>new Promise(r=>{resolve=r;}));
  const loading=flow.load();expect(flow.data.value).toBe(original);expect(flow.form.keyword).toBe("尚未查询的输入");
  resolve({serverNow:time,items:[task()],page:1,pageSize:20,total:1});await loading;expect(flow.form.keyword).toBe("尚未查询的输入");expect(flow.data.value?.total).toBe(1);
});
