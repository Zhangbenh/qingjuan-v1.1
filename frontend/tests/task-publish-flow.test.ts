import { beforeEach, afterEach, describe, expect, it, vi } from "vitest";
import { effectScope, nextTick, reactive, type EffectScope } from "vue";
import { LiveApiError } from "../src/live/http";
import { readPending, writePending } from "../src/live/tasks/pending";
import { body, newer, paper, task, time, uuid } from "./task-support";
const ctx = vi.hoisted(() => ({ route:{} as any,session:{} as any,api:{} as any,papers:{} as any,roster:{} as any,replace:vi.fn(),push:vi.fn(),confirm:vi.fn(),leave:undefined as undefined | (()=>Promise<boolean>) }));
vi.mock("vue-router", () => ({ useRoute:()=>ctx.route,useRouter:()=>({ replace:ctx.replace,push:ctx.push,currentRoute:{ value:ctx.route } }),onBeforeRouteLeave:(callback:()=>Promise<boolean>)=>{ctx.leave=callback;} }));
vi.mock("element-plus",()=>({ ElMessageBox:{ confirm:ctx.confirm } }));
vi.mock("../src/live/session",()=>({ useLiveSession:()=>ctx.session }));
vi.mock("../src/live/tasks/api",()=>({ useTaskApi:()=>ctx.api }));
vi.mock("../src/live/papers/api",()=>({ usePaperApi:()=>ctx.papers }));
vi.mock("../src/live/roster/api",()=>({ useRosterApi:()=>ctx.roster }));
import { usePublishTask } from "../src/live/tasks/publish-flow";
let scope: EffectScope, store: Map<string,string>;
beforeEach(()=>{
  vi.spyOn(console,"warn").mockImplementation(()=>{}); store=new Map(); vi.stubGlobal("sessionStorage",{ getItem:(k:string)=>store.get(k)??null,setItem:(k:string,v:string)=>store.set(k,v),removeItem:(k:string)=>store.delete(k) });
  ctx.route=reactive({ params:{},query:{ paperId:uuid(10) },path:"/live/teacher/tasks/new",fullPath:"/live/teacher/tasks/new" }); ctx.session=reactive({ principalKey:`${uuid(1)}:teacher`,user:{ id:uuid(1) },scopeEpoch:1,checking:false,busy:false,error:"",state:{ authenticated:true },ensureSession:vi.fn() });
  ctx.api={ get:vi.fn(),publish:vi.fn() }; ctx.papers={ get:vi.fn().mockResolvedValue(paper()),list:vi.fn().mockResolvedValue({ items:[paper()],total:1,page:1,pageSize:20 }) }; ctx.roster={ listClasses:vi.fn().mockResolvedValue({ items:[],total:0,page:1,pageSize:20 }),getTeachers:vi.fn() };
  ctx.confirm.mockReset().mockResolvedValue(true); ctx.replace.mockReset().mockResolvedValue(undefined); ctx.push.mockReset().mockImplementation(async(path:string)=>{ ctx.route.path=path; }); scope=effectScope();
});
afterEach(()=>{ scope.stop();vi.unstubAllGlobals();vi.restoreAllMocks(); });
async function flush(){ for(let n=0;n<5;n++){ await Promise.resolve();await nextTick(); } }
function use(){ return scope.run(usePublishTask)!; }
function classroom(){ return { id:uuid(30),name:"验证1班",schoolYear:"2026-2027",gradeLevel:5,classNumber:1,managedBy:uuid(1),status:"active" as const,studentCount:3,eligibleStudentCount:2,updatedAt:time,allowedActions:["read" as const,"publish" as const],subjectEligible:true }; }
async function ready(){ const f=use();await flush();f.form.title="科学周练";f.form.instructions="独立作答";f.toggleClass(classroom(),true);return f; }
describe("发布确认、原请求与跨刷新恢复",()=>{
  it("发出前持久化；成功只建一次，任务已确认后导航失败仍可打开",async()=>{
    const f=await ready();ctx.push.mockRejectedValueOnce(new Error("navigation failed"));ctx.api.publish.mockImplementation(async(b:any)=>{expect(readPending(uuid(1))?.body.requestId).toBe(b.requestId);return {task:task(b),replayed:false};});
    await f.publish();expect(ctx.api.publish).toHaveBeenCalledTimes(1);expect(f.confirmed.value?.taskId).toBe(f.pending.value?.body.requestId);expect(readPending(uuid(1))?.phase).toBe("confirmed");await f.publish();expect(ctx.api.publish).toHaveBeenCalledTimes(1);await f.openTask();expect(readPending(uuid(1))).toBeNull();
  });
  it("存储失败绝不先发POST",async()=>{const f=await ready();vi.stubGlobal("sessionStorage",{getItem:()=>null,setItem:()=>{throw new Error("blocked");}});await f.publish();expect(ctx.api.publish).not.toHaveBeenCalled();expect(f.storageError.value).toBe(true);});
  it("503未知后刷新保持ID；重试遇401或CSRF错误也不丢原请求",async()=>{
    const f=await ready();ctx.api.publish.mockRejectedValue(new LiveApiError(503,"DEPENDENCY_UNAVAILABLE","unknown"));await f.publish();const original=f.pending.value!.body;scope.stop();scope=effectScope();ctx.api.get.mockRejectedValue(new LiveApiError(404,"RESOURCE_NOT_FOUND","missing"));const restored=use();await flush();expect(restored.pending.value?.body).toEqual(original);
    ctx.api.publish.mockRejectedValue(new LiveApiError(403,"CSRF_INVALID","csrf"));await restored.retry();expect(restored.pending.value?.body).toEqual(original);expect(readPending(uuid(1))?.body.requestId).toBe(original.requestId);expect(ctx.api.publish.mock.calls.at(-1)?.[0]).toEqual(original);
  });
  it("重读404不能换新编号，也不能自动POST",async()=>{writePending({version:2,ownerId:uuid(1),phase:"pending",body:body()});ctx.api.get.mockRejectedValue(new LiveApiError(404,"RESOURCE_NOT_FOUND","missing"));const f=use();await flush();expect(f.error.value).toContain("仍可能");expect(ctx.api.publish).not.toHaveBeenCalled();await f.publish();expect(ctx.api.publish).not.toHaveBeenCalled();expect(f.pending.value?.body.requestId).toBe(uuid(20));});
  it("已经确认的恢复记录遇GET503只允许读和打开，不退回POST",async()=>{writePending({version:2,ownerId:uuid(1),phase:"confirmed",taskId:uuid(20),body:body()});ctx.api.get.mockRejectedValue(new LiveApiError(503,"DEPENDENCY_UNAVAILABLE","temporary"));const f=use();await flush();await f.retry();expect(ctx.api.publish).not.toHaveBeenCalled();expect(readPending(uuid(1))?.taskId).toBe(uuid(20));await f.openTask();expect(ctx.push).toHaveBeenCalledWith(`/live/teacher/tasks/${uuid(20)}/overview`);});
  it("守卫重定向账户不是进入任务，已知taskId继续保留",async()=>{const f=await ready();ctx.api.publish.mockImplementation((b:any)=>({task:task(b),replayed:false}));ctx.push.mockImplementation(async()=>{ctx.route.path="/live/account";});await f.publish();expect(readPending(uuid(1))?.phase).toBe("confirmed");expect(f.confirmed.value).not.toBeNull();});
  it("首发409冻结原预览；显式重读后才采用新版本，不自动发",async()=>{const f=await ready();ctx.api.publish.mockRejectedValue(new LiveApiError(409,"UPDATE_CONFLICT","stale"));await f.publish();expect(f.conflict.value).toBe(true);expect(f.paper.value?.updatedAt).toBe(time);expect(f.pending.value).toBeNull();ctx.papers.get.mockResolvedValue({...paper(),updatedAt:newer});await f.rereadPaper();expect(f.paper.value?.updatedAt).toBe(newer);expect(f.conflict.value).toBe(false);expect(ctx.api.publish).toHaveBeenCalledTimes(1);});
  it("未知请求重试409可重确认版本，原ID及业务参数不变",async()=>{writePending({version:2,ownerId:uuid(1),phase:"pending",body:body()});ctx.api.get.mockRejectedValue(new LiveApiError(404,"RESOURCE_NOT_FOUND","missing"));const f=use();await flush();ctx.api.publish.mockRejectedValue(new LiveApiError(409,"UPDATE_CONFLICT","stale"));await f.retry();expect(f.conflict.value).toBe(true);ctx.papers.get.mockResolvedValue({...paper(),updatedAt:newer});await f.recheckPendingVersion();expect(f.pending.value?.body).toEqual({...body(),expectedPaperUpdatedAt:newer});expect(ctx.api.publish).toHaveBeenCalledTimes(1);});
  it("同用户核验只重核班级，不推进预览时间令牌",async()=>{const f=await ready();ctx.papers.get.mockResolvedValue({...paper(),updatedAt:newer});ctx.session.scopeEpoch++;await flush();expect(f.paper.value?.updatedAt).toBe(time);expect(ctx.papers.get).toHaveBeenCalledTimes(1);});
  it("双击发布只弹一个确认且只发一次请求",async()=>{const f=await ready();let resolve!: (v:boolean)=>void;ctx.confirm.mockImplementationOnce(()=>new Promise((r)=>{resolve=r;}));const first=f.publish(),second=f.publish();expect(ctx.confirm).toHaveBeenCalledTimes(1);ctx.api.publish.mockImplementation((b:any)=>({task:task(b),replayed:false}));resolve(true);await Promise.all([first,second]);expect(ctx.api.publish).toHaveBeenCalledTimes(1);});
  it("普通表单离开只有继续或放弃，不会自动发布",async()=>{const f=await ready();ctx.confirm.mockRejectedValueOnce(new Error("cancel"));expect(await ctx.leave!()).toBe(false);expect(f.form.title).toBe("科学周练");ctx.confirm.mockResolvedValueOnce(true);expect(await ctx.leave!()).toBe(true);expect(ctx.api.publish).not.toHaveBeenCalled();});
  it("503后到期明确拒绝只释放原未确认请求，保留时间设置，下一编号须再次主动确认",async()=>{
    const f=await ready();f.form.opensAt="2026-11-11 09:10:00";f.form.closesAt="2026-11-11 10:00:00";f.form.timeLimitMinutes="30";
    ctx.api.publish.mockRejectedValueOnce(new LiveApiError(503,"DEPENDENCY_UNAVAILABLE","unknown"));await f.publish();const original=f.pending.value!.body;
    expect(original).toMatchObject({opensAt:"2026-11-11T01:10:00.000000Z",closesAt:"2026-11-11T02:00:00.000000Z",timeLimitMinutes:30});
    ctx.api.publish.mockRejectedValueOnce(new LiveApiError(409,"PUBLISH_WINDOW_EXPIRED","expired"));await f.retry();
    expect(f.pending.value).toBeNull();expect(readPending(uuid(1))).toBeNull();expect(f.form.closesAt).toBe("2026-11-11 10:00:00");expect(f.error.value).toContain("主动确认新发布");
    f.form.closesAt="2026-11-12 10:00:00";expect(ctx.api.publish).toHaveBeenCalledTimes(2);
    ctx.api.publish.mockImplementation(async(b:any)=>({task:task(b),replayed:false}));await f.publish();
    expect(ctx.api.publish).toHaveBeenCalledTimes(3);expect(ctx.api.publish.mock.calls[2][0].requestId).not.toBe(original.requestId);
  });
  it("迟到到期拒绝不能删除换人后的旧owner恢复记录",async()=>{
    const f=await ready();ctx.api.publish.mockImplementation(async()=>{ctx.session.user={id:uuid(2)};ctx.session.principalKey=`${uuid(2)}:teacher`;throw new LiveApiError(409,"PUBLISH_WINDOW_EXPIRED","expired");});
    await f.publish();expect(readPending(uuid(1))?.phase).toBe("pending");expect(readPending(uuid(2))).toBeNull();
  });
  it("原请求CAS重核只换卷令牌，时限和业务参数完全保留",async()=>{
    const b={...body(),opensAt:"2026-11-11T01:10:00Z",closesAt:"2026-11-11T02:00:00Z",timeLimitMinutes:30};
    writePending({version:2,ownerId:uuid(1),phase:"pending",body:b});ctx.api.get.mockRejectedValue(new LiveApiError(404,"RESOURCE_NOT_FOUND","missing"));const f=use();await flush();
    ctx.api.publish.mockRejectedValue(new LiveApiError(409,"UPDATE_CONFLICT","stale"));await f.retry();ctx.papers.get.mockResolvedValue({...paper(),updatedAt:newer});await f.recheckPendingVersion();
    expect(f.pending.value?.body).toEqual({...b,expectedPaperUpdatedAt:newer});expect(f.form.timeLimitMinutes).toBe("30");expect(f.form.opensAt).toBe("2026-11-11 09:10:00");
  });
  it("刷新恢复未知请求后到期可恢复同一试卷与选班能力，调整后主动发布新ID",async()=>{
    const b={...body(),closesAt:"2026-11-11T02:00:00Z",timeLimitMinutes:30};writePending({version:2,ownerId:uuid(1),phase:"pending",body:b});
    ctx.api.get.mockRejectedValue(new LiveApiError(404,"RESOURCE_NOT_FOUND","missing"));const f=use();await flush();expect(f.paper.value).toBeNull();
    ctx.roster.listClasses.mockResolvedValue({items:[classroom()],total:1,page:1,pageSize:20});ctx.roster.getTeachers.mockResolvedValue({classId:uuid(30),teachers:[{teacherId:uuid(1),subject:"科学"}]});
    ctx.api.publish.mockRejectedValueOnce(new LiveApiError(409,"PUBLISH_WINDOW_EXPIRED","expired"));await f.retry();
    expect(f.pending.value).toBeNull();expect(f.paper.value?.id).toBe(b.paperId);expect(f.classes.value).toHaveLength(1);expect(f.selectedClasses.value.map(row=>row.id)).toEqual([uuid(30)]);expect(f.audience.value).toBe("class");expect(f.form.timeLimitMinutes).toBe("30");expect(f.notice.value).toContain("重新核对");
    f.form.closesAt="2026-11-12 10:00:00";f.toggleClass(f.classes.value[0]!,true);expect(ctx.api.publish).toHaveBeenCalledTimes(1);
    ctx.api.publish.mockImplementation(async(value:any)=>({task:task(value),replayed:false}));await f.publish();
    expect(ctx.api.publish).toHaveBeenCalledTimes(2);expect(ctx.api.publish.mock.calls[1][0].requestId).not.toBe(b.requestId);expect(f.confirmed.value).not.toBeNull();
  });
  it("指定学生跨搜索保留勾选，发布只提交去重后的学生",async()=>{
    const f=await ready(); const pupil={ id:uuid(51),name:"甲",identityNumber:"001",status:"active" as const,classId:uuid(30),canManage:false }; const other={ ...pupil,id:uuid(52),name:"乙",identityNumber:"002" };
    ctx.roster.listStudents=vi.fn().mockResolvedValueOnce({ items:[pupil,other],total:2,page:1,pageSize:20 }).mockResolvedValueOnce({ items:[other],total:1,page:1,pageSize:20 });
    f.setAudience("students"); await flush(); expect(f.studentRows.value.map(row=>row.id)).toEqual([uuid(51),uuid(52)]);
    f.toggleStudent(pupil,true); f.studentFilters.keyword="乙"; await f.searchStudents(); await flush();
    expect(f.studentRows.value.map(row=>row.id)).toEqual([uuid(52)]); expect(f.selectedStudentList.value.map(row=>row.id)).toEqual([uuid(51)]);
    ctx.api.publish.mockImplementation(async(value:any)=>{ const published=task(value); published.classes=[{ ...published.classes[0], expected:1 }]; published.progress={ ...published.progress, expected:1 }; return { task:published, replayed:false }; });
    await f.publish(); expect(ctx.api.publish.mock.calls[0][0].studentIds).toEqual([uuid(51)]); expect(ctx.api.publish.mock.calls[0][0].studentClasses).toEqual([{ studentId: uuid(51), classId: uuid(30) }]); expect(ctx.api.publish.mock.calls[0][0].classIds).toEqual([uuid(30)]);
  });
  it("指定学生可以勾选多个同学年的班，搜索一个班不会清掉另一个班",async()=>{
    const f=await ready(); const second={ ...classroom(), id:uuid(31), name:"验证2班" };
    const pupilA={ id:uuid(51),name:"甲",identityNumber:"001",status:"active" as const,classId:uuid(30),canManage:false };
    const pupilB={ id:uuid(52),name:"乙",identityNumber:"002",status:"active" as const,classId:uuid(31),canManage:false };
    ctx.roster.listStudents=vi.fn(async(classId:string, query?: { keyword?: string })=>({ items: classId===uuid(31) && query?.keyword ? [] : classId===uuid(31) ? [pupilB] : [pupilA], total: classId===uuid(31) && query?.keyword ? 0 : 1, page:1, pageSize:20 }));
    f.toggleClass(second,true); f.setAudience("students"); await flush();
    expect(f.audience.value).toBe("students"); expect(f.activeClassId.value).toBe(uuid(30));
    f.toggleStudent(pupilA,true); f.showClassRoster(uuid(31)); await flush(); f.toggleStudent(pupilB,true);
    f.studentFilters.keyword="乙"; await f.searchStudents(); await flush();
    expect(f.selectedStudentList.value.map(row=>row.id).sort()).toEqual([uuid(51),uuid(52)]); expect(f.studentRows.value).toEqual([]);
    ctx.api.publish.mockImplementation(async(value:any)=>{ const published=task(value); published.classes=published.classes.map((item:any)=>({ ...item, expected:1 })); published.progress={ ...published.progress, expected:2 }; return { task:published, replayed:false }; });
    await f.publish(); const sent=ctx.api.publish.mock.calls[0][0];
    expect(sent.classIds).toEqual([uuid(30),uuid(31)]); expect(sent.studentIds).toEqual([uuid(51),uuid(52)]); expect(sent.studentClasses).toEqual([{ studentId: uuid(51), classId: uuid(30) }, { studentId: uuid(52), classId: uuid(31) }]);
    expect(ctx.confirm.mock.calls[0][0]).toContain("验证1班：甲（001）"); expect(ctx.confirm.mock.calls[0][0]).toContain("验证2班：乙（002）");
  });
  it("取消一个班只去掉该班已选学生",async()=>{
    const f=await ready(); const second={ ...classroom(), id:uuid(31), name:"验证2班" };
    const pupilA={ id:uuid(51),name:"甲",identityNumber:"001",status:"active" as const,classId:uuid(30),canManage:false };
    const pupilB={ id:uuid(52),name:"乙",identityNumber:"002",status:"active" as const,classId:uuid(31),canManage:false };
    ctx.roster.listStudents=vi.fn(async(classId:string)=>({ items:[classId===uuid(31)?pupilB:pupilA], total:1, page:1, pageSize:20 }));
    f.toggleClass(second,true); f.setAudience("students"); await flush(); f.toggleStudent(pupilA,true); f.showClassRoster(uuid(31)); await flush(); f.toggleStudent(pupilB,true);
    f.toggleClass(second,false);
    expect(f.selectedClasses.value.map(row=>row.id)).toEqual([uuid(30)]); expect(f.selectedStudentList.value.map(row=>row.id)).toEqual([uuid(51)]); expect(f.activeClassId.value).toBe(uuid(30));
  });
  it("还有班没选人时不能发布",async()=>{
    const f=await ready(); const second={ ...classroom(), id:uuid(31), name:"验证2班" };
    const pupilA={ id:uuid(51),name:"甲",identityNumber:"001",status:"active" as const,classId:uuid(30),canManage:false };
    ctx.roster.listStudents=vi.fn().mockResolvedValue({ items:[pupilA], total:1, page:1, pageSize:20 });
    f.toggleClass(second,true); f.setAudience("students"); await flush(); f.toggleStudent(pupilA,true);
    expect(f.canPublish.value).toBe(false); expect(f.emptyClassMessage.value).toContain("验证2班还没有选择学生"); expect(f.emptyClassMessage.value).toContain("每个已选班级至少选择一人");
    await f.publish(); expect(ctx.api.publish).not.toHaveBeenCalled(); expect(ctx.confirm).not.toHaveBeenCalled();
  });
  it("重试收到范围冲突后解除冻结并保留已选学生",async()=>{
    const f=await ready(); const pupil={ id:uuid(51),name:"甲",identityNumber:"001",status:"active" as const,classId:uuid(30),canManage:false };
    ctx.roster.listStudents=vi.fn().mockResolvedValue({ items:[pupil],total:1,page:1,pageSize:20 });
    f.setAudience("students"); await flush(); f.toggleStudent(pupil,true);
    ctx.api.publish.mockRejectedValueOnce(new LiveApiError(503,"DEPENDENCY_UNAVAILABLE","unknown")); await f.publish();
    expect(f.pending.value?.body.studentIds).toEqual([uuid(51)]);
    ctx.api.publish.mockRejectedValueOnce(new LiveApiError(409,"SCOPE_CONFLICT","scope")); await f.retry();
    expect(f.pending.value).toBeNull(); expect(readPending(uuid(1))).toBeNull(); expect(f.audience.value).toBe("students"); expect(f.selectedStudentList.value.map(row=>row.id)).toEqual([uuid(51)]); expect(f.error.value).toContain("保留");
  });
  it("范围冲突后两个班和两边的学生都还在",async()=>{
    const f=await ready(); const second={ ...classroom(), id:uuid(31), name:"验证2班" };
    const pupilA={ id:uuid(51),name:"甲",identityNumber:"001",status:"active" as const,classId:uuid(30),canManage:false };
    const pupilB={ id:uuid(52),name:"乙",identityNumber:"002",status:"active" as const,classId:uuid(31),canManage:false };
    ctx.roster.listStudents=vi.fn(async(classId:string)=>({ items:[classId===uuid(31)?pupilB:pupilA], total:1, page:1, pageSize:20 }));
    f.toggleClass(second,true); f.setAudience("students"); await flush(); f.toggleStudent(pupilA,true); f.showClassRoster(uuid(31)); await flush(); f.toggleStudent(pupilB,true);
    ctx.api.publish.mockImplementation(async(value:any)=>{ const published=task(value); published.classes=published.classes.map((item:any)=>({ ...item, expected:1 })); published.progress={ ...published.progress, expected:2 }; return { task:published, replayed:false }; });
    ctx.api.publish.mockRejectedValueOnce(new LiveApiError(503,"DEPENDENCY_UNAVAILABLE","unknown")); await f.publish();
    expect(f.pending.value?.body.studentIds).toEqual([uuid(51),uuid(52)]); expect(f.pending.value?.body.classIds).toEqual([uuid(30),uuid(31)]);
    ctx.api.publish.mockRejectedValueOnce(new LiveApiError(409,"SCOPE_CONFLICT","scope")); await f.retry();
    expect(f.pending.value).toBeNull(); expect(f.audience.value).toBe("students");
    expect(f.selectedClasses.value.map(row=>row.id)).toEqual([uuid(30),uuid(31)]);
    expect(f.selectedStudentList.value.map(row=>row.id).sort()).toEqual([uuid(51),uuid(52)]);
  });
  it("切班读取失败时清空当前花名册，不留下一班的学生",async()=>{
    const f=await ready(); const second={ ...classroom(), id:uuid(31), name:"验证2班" };
    const pupilA={ id:uuid(51),name:"甲",identityNumber:"001",status:"active" as const,classId:uuid(30),canManage:false };
    ctx.roster.listStudents=vi.fn(async(classId:string)=>{ if (classId===uuid(31)) throw new LiveApiError(503,"DEPENDENCY_UNAVAILABLE","roster"); return { items:[pupilA], total:1, page:1, pageSize:20 }; });
    f.toggleClass(second,true); f.setAudience("students"); await flush(); f.toggleStudent(pupilA,true);
    f.showClassRoster(uuid(31)); await flush();
    expect(f.activeClassId.value).toBe(uuid(31)); expect(f.studentRows.value).toEqual([]); expect(f.studentError.value).toBeTruthy();
    expect(f.selectedStudentList.value.map(row=>row.id)).toEqual([uuid(51)]);
  });
  it("指定学生的待核对请求过期后仍保留指定模式和原名单",async()=>{
    const second={ ...classroom(), id:uuid(31), name:"验证2班" };
    const pendingBody={ ...body(), classIds:[uuid(30),uuid(31)], studentIds:[uuid(51),uuid(52)], studentClasses:[{ studentId:uuid(51), classId:uuid(30) },{ studentId:uuid(52), classId:uuid(31) }], closesAt:"2026-11-11T02:00:00.000000Z" };
    writePending({ version:2, ownerId:uuid(1), phase:"pending", body:pendingBody });
    ctx.api.get.mockRejectedValue(new LiveApiError(404,"RESOURCE_NOT_FOUND","missing")); const f=use(); await flush();
    ctx.roster.listClasses.mockResolvedValue({ items:[classroom(), second], total:2, page:1, pageSize:20 });
    ctx.roster.getTeachers.mockImplementation(async(classId:string)=>({ classId, teachers:[{ teacherId:uuid(1), subject:"科学" }] }));
    ctx.roster.listStudents=vi.fn(async(classId:string)=>({ items:[{ id:classId===uuid(31)?uuid(52):uuid(51), name:classId===uuid(31)?"乙":"甲", identityNumber:classId===uuid(31)?"002":"001", status:"active" as const, classId, canManage:false }], total:1, page:1, pageSize:100 }));
    ctx.api.publish.mockRejectedValueOnce(new LiveApiError(409,"PUBLISH_WINDOW_EXPIRED","expired")); await f.retry();
    expect(f.pending.value).toBeNull(); expect(f.audience.value).toBe("students");
    expect(f.selectedClasses.value.map(row=>row.id)).toEqual([uuid(30),uuid(31)]);
    expect(f.selectedStudentList.value.map(row=>`${row.id}:${row.classId}`).sort()).toEqual([`${uuid(51)}:${uuid(30)}`, `${uuid(52)}:${uuid(31)}`]);
  });
  it("已选班在第二页，过期恢复后班级仍勾选且学生名单还在",async()=>{
    const onPage={ ...classroom(), id:uuid(32), name:"第一页班" };
    const offPage={ ...classroom(), id:uuid(33), name:"第二页班", createdAt:time, managedByName:"教师" };
    const pendingBody={ ...body(), classIds:[uuid(33)], studentIds:[uuid(51)], studentClasses:[{ studentId:uuid(51), classId:uuid(33) }], closesAt:"2026-11-11T02:00:00.000000Z" };
    writePending({ version:2, ownerId:uuid(1), phase:"pending", body:pendingBody });
    ctx.api.get.mockRejectedValue(new LiveApiError(404,"RESOURCE_NOT_FOUND","missing")); const f=use(); await flush();
    ctx.roster.listClasses.mockImplementation(async(filters?: { page?: number })=>{ expect(filters?.page ?? 1).toBe(1); return { items:[onPage], total:21, page:1, pageSize:20 }; });
    ctx.roster.getClass=vi.fn(async(id:string)=>id===uuid(33)?offPage:Promise.reject(new LiveApiError(404,"RESOURCE_NOT_FOUND","missing")));
    ctx.roster.getTeachers.mockImplementation(async(classId:string)=>({ classId, teachers:[{ teacherId:uuid(1), subject:"科学" }] }));
    ctx.roster.listStudents=vi.fn(async()=>({ items:[{ id:uuid(51), name:"甲", identityNumber:"001", status:"active" as const, classId:uuid(33), canManage:false }], total:1, page:1, pageSize:20 }));
    ctx.api.publish.mockRejectedValueOnce(new LiveApiError(409,"PUBLISH_WINDOW_EXPIRED","expired")); await f.retry();
    expect(f.pending.value).toBeNull(); expect(f.audience.value).toBe("students");
    expect(f.classes.value.map(row=>row.id)).toEqual([uuid(32)]);
    expect(f.selectedClasses.value.map(row=>row.id)).toEqual([uuid(33)]);
    expect(f.selectedClasses.value[0]?.name).toBe("第二页班");
    expect(f.selectedStudentList.value.map(row=>`${row.id}:${row.classId}`)).toEqual([`${uuid(51)}:${uuid(33)}`]);
    expect(ctx.roster.getClass).toHaveBeenCalledWith(uuid(33));
  });
});
describe("指定学生名单翻页、每班总数与选择保留",()=>{
  const cls=(n:number)=>uuid(n);
  const pupils=(classId:string,count:number,base:number)=>Array.from({length:count},(_,i)=>({ id:uuid(base+i),name:`学生${i+1}`,identityNumber:String(20220400+i),status:"active" as const,classId,canManage:false }));
  const pageOf=(list:any[],query:any)=>{ const rows=query?.keyword?list.filter((p)=>p.name.includes(query.keyword)):list; const page=query?.page??1; return { items:rows.slice((page-1)*20,page*20),total:rows.length,page,pageSize:20 }; };
  function gate(){ let release!:()=>void; const wait=new Promise<void>((resolve)=>{ release=resolve; }); return { wait,release }; }
  async function twoClasses(){
    const f=await ready(); const second={ ...classroom(),id:uuid(31),name:"验证2班" };
    const a=pupils(uuid(30),27,100), b=pupils(uuid(31),5,200);
    f.toggleClass(second,true);
    return { f,a,b };
  }
  it("加载第2页期间总数保持27，页码不被拉回第1页，请求顺序为1、2",async()=>{
    const { f,a }=await twoClasses(); const g=gate(); const pages:number[]=[];
    ctx.roster.listStudents=vi.fn(async(_c:string,query:any)=>{ pages.push(query.page); if(query.page===2) await g.wait; return pageOf(a,query); });
    f.setAudience("students"); await flush();
    expect(f.studentTotal.value).toBe(27); expect(f.studentRows.value).toHaveLength(20);
    f.studentFilters.page=2; const loading=f.loadStudents(); await flush();
    expect(f.studentLoading.value).toBe(true); expect(f.studentTotal.value).toBe(27); expect(f.studentFilters.page).toBe(2);
    expect(f.studentRows.value).toHaveLength(20); // previous rows stay visible: no empty flash
    g.release(); await loading; await flush();
    expect(pages).toEqual([1,2]); expect(f.studentFilters.page).toBe(2); expect(f.studentTotal.value).toBe(27);
    expect(f.studentRows.value.map(row=>row.name)).toEqual(Array.from({length:7},(_,i)=>`学生${21+i}`));
  });
  it("第2页读取失败时仍停在第2页，总数不清零，错误保持可见",async()=>{
    const { f,a }=await twoClasses();
    ctx.roster.listStudents=vi.fn(async(_c:string,query:any)=>{ if(query.page===2) throw new LiveApiError(503,"DEPENDENCY_UNAVAILABLE","roster"); return pageOf(a,query); });
    f.setAudience("students"); await flush(); f.studentFilters.page=2; await f.loadStudents(); await flush();
    expect(f.studentFilters.page).toBe(2); expect(f.studentTotal.value).toBe(27); expect(f.studentError.value).toBeTruthy();
    expect(f.studentRows.value).toEqual([]); expect(f.studentLoading.value).toBe(false);
  });
  it("每个班单独记住自己的总数和页码，切班立即显示该班自己的总数",async()=>{
    const { f,a,b }=await twoClasses();
    ctx.roster.listStudents=vi.fn(async(classId:string,query:any)=>pageOf(classId===uuid(31)?b:a,query));
    f.setAudience("students"); await flush(); f.studentFilters.page=2; await f.loadStudents(); await flush();
    expect(f.studentTotal.value).toBe(27);
    f.showClassRoster(uuid(31)); await flush();
    expect(f.studentFilters.page).toBe(1); expect(f.studentTotal.value).toBe(5); expect(f.studentRows.value).toHaveLength(5);
    const slow=gate(); ctx.roster.listStudents=vi.fn(async(classId:string,query:any)=>{ await slow.wait; return pageOf(classId===uuid(31)?b:a,query); });
    f.showClassRoster(uuid(30)); // back to class A while its request is pending
    expect(f.studentFilters.page).toBe(2); expect(f.studentTotal.value).toBe(27); expect(f.activeClassId.value).toBe(uuid(30));
    slow.release(); await flush();
    expect(f.studentRows.value.map(row=>row.classId)).toEqual(Array(7).fill(uuid(30)));
  });
  it("切班失败后不显示上一个班的学生，只留空名单和错误；加载中也不显示",async()=>{
    const { f,a }=await twoClasses(); const g=gate();
    ctx.roster.listStudents=vi.fn(async(classId:string,query:any)=>{ if(classId===uuid(31)){ await g.wait; throw new LiveApiError(503,"DEPENDENCY_UNAVAILABLE","roster"); } return pageOf(a,query); });
    f.setAudience("students"); await flush(); expect(f.studentRows.value).toHaveLength(20);
    f.showClassRoster(uuid(31)); await flush();
    expect(f.studentLoading.value).toBe(true); expect(f.studentRows.value).toEqual([]);
    g.release(); await flush();
    expect(f.activeClassId.value).toBe(uuid(31)); expect(f.studentRows.value).toEqual([]); expect(f.studentError.value).toBeTruthy();
    expect(f.studentRows.value.some(row=>row.classId===uuid(30))).toBe(false);
  });
  it("翻页只用上次提交的搜索词，输入了但没点搜索的词不生效",async()=>{
    const { f,a }=await twoClasses(); const list=[...a,...pupils(uuid(30),30,300).map((p,i)=>({ ...p,name:`乙同学${i+1}` }))];
    const keywords:string[]=[]; ctx.roster.listStudents=vi.fn(async(_c:string,query:any)=>{ keywords.push(query.keyword); return pageOf(list,query); });
    f.setAudience("students"); await flush();
    f.studentFilters.keyword="乙"; f.studentFilters.page=2; await f.loadStudents(); await flush();
    expect(keywords.at(-1)).toBe("");
    await f.searchStudents(); await flush(); expect(keywords.at(-1)).toBe("乙"); expect(f.studentFilters.page).toBe(1);
    f.studentFilters.keyword="丙"; f.studentFilters.page=2; await f.loadStudents(); await flush();
    expect(keywords.at(-1)).toBe("乙"); expect(f.studentFilters.page).toBe(2);
    f.studentFilters.keyword=""; f.studentFilters.page=1; await f.loadStudents(); await flush();
    expect(keywords.at(-1)).toBe("乙");
    await f.searchStudents(); await flush(); expect(keywords.at(-1)).toBe("");
  });
  it("每个班的搜索词分开保存，切班后输入框显示该班已提交的词",async()=>{
    const { f,a,b }=await twoClasses();
    ctx.roster.listStudents=vi.fn(async(classId:string,query:any)=>pageOf(classId===uuid(31)?b:a,query));
    f.setAudience("students"); await flush(); f.studentFilters.keyword="学生2"; await f.searchStudents(); await flush();
    f.studentFilters.keyword="未提交"; f.showClassRoster(uuid(31)); await flush(); expect(f.studentFilters.keyword).toBe("");
    f.showClassRoster(uuid(30)); await flush(); expect(f.studentFilters.keyword).toBe("学生2"); expect(f.studentTotal.value).toBe(9);
  });
  it("选择超过500人时发布按钮不可用并写明原因，500人以内没有提示",async()=>{
    const f=await ready(); const many=pupils(uuid(30),501,1000);
    ctx.roster.listStudents=vi.fn(async(_c:string,query:any)=>pageOf(many,query)); f.setAudience("students"); await flush();
    many.slice(0,500).forEach(p=>f.toggleStudent(p,true));
    expect(f.studentLimitMessage.value).toBe(""); expect(f.canPublish.value).toBe(true);
    f.toggleStudent(many[500]!,true);
    expect(f.canPublish.value).toBe(false); expect(f.studentLimitMessage.value).toContain("最多 500 人，已选 501 人");
    f.toggleStudent(many[500]!,false); expect(f.studentLimitMessage.value).toBe(""); expect(f.canPublish.value).toBe(true);
  });
  it("翻页、搜索、切班之后，各班已勾选的学生都还在，发布提交的就是这些人",async()=>{
    const { f,a,b }=await twoClasses();
    ctx.roster.listStudents=vi.fn(async(classId:string,query:any)=>pageOf(classId===uuid(31)?b:a,query));
    f.setAudience("students"); await flush(); f.toggleStudent(a[0]!,true);
    f.studentFilters.page=2; await f.loadStudents(); await flush(); f.toggleStudent(a[25]!,true);
    f.studentFilters.keyword="学生3"; await f.searchStudents(); await flush();
    f.showClassRoster(uuid(31)); await flush(); f.toggleStudent(b[1]!,true);
    f.showClassRoster(uuid(30)); await flush();
    expect(f.selectedStudentList.value.map(row=>row.id).sort()).toEqual([a[0]!.id,a[25]!.id,b[1]!.id].sort());
    expect(f.selectedStudentList.value).toHaveLength(3);
    ctx.api.publish.mockImplementation(async(value:any)=>{ const published=task(value); published.classes=published.classes.map((item:any)=>({ ...item,expected:item.classId===uuid(30)?2:1 })); published.progress={ ...published.progress,expected:3 }; return { task:published,replayed:false }; });
    await f.publish(); const sent=ctx.api.publish.mock.calls[0][0];
    expect(sent.studentIds).toEqual([a[0]!.id,a[25]!.id,b[1]!.id].sort()); expect(new Set(sent.studentIds).size).toBe(3);
  });
});
