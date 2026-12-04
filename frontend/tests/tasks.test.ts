import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { useLiveSession } from "../src/live/session";
import { useTaskApi } from "../src/live/tasks/api";
import { assertCollection, assertPublishResult, assertTaskDetail, collectionFilters, normalizePublish, taskFilters } from "../src/live/tasks/model";
import { clearPending, readPending, writePending } from "../src/live/tasks/pending";
import { body, collection, newer, task, time, uuid } from "./task-support";
let store: Map<string,string>;
beforeEach(() => { store = new Map(); vi.stubGlobal("sessionStorage", { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string,v: string) => store.set(k,v), removeItem: (k: string) => store.delete(k) }); });
afterEach(() => vi.unstubAllGlobals());
describe("发布请求与任务投影", () => {
  it("规范化业务参数不截断原始时间；同科班级去重排序", () => { const value = normalizePublish({ ...body(), requestId: uuid(20).toUpperCase(), classIds: [uuid(32), uuid(30), uuid(32)], title: " 科学周练 ", instructions: " 原文\n " }); expect(value.classIds).toEqual([uuid(30),uuid(32)]); expect(value.title).toBe("科学周练"); expect(value.instructions).toBe(" 原文\n "); expect(value.expectedPaperUpdatedAt).toBe(time); expect(value.studentIds).toBeUndefined(); });
  it("指定学生编号去重排序，人数必须等于返回的应交人数", () => { const value = normalizePublish({ ...body(), studentIds: [uuid(52).toUpperCase(), uuid(51), uuid(52)] }); expect(value.studentIds).toEqual([uuid(51), uuid(52)]); const published = task(value); published.classes = [{ ...published.classes[0]!, expected: 2 }]; published.progress = { ...published.progress, expected: 2 }; expect(() => assertPublishResult({ task: published, replayed: false }, value, uuid(1))).not.toThrow(); published.progress.expected = 3; expect(() => assertPublishResult({ task: published, replayed: false }, value, uuid(1))).toThrow(); });
  it("指定学生可以分布在多个班，应交人数等于各班人数之和", () => { const value = normalizePublish({ ...body(), classIds: [uuid(31), uuid(30)], studentIds: [uuid(52), uuid(51)] }); expect(value.classIds).toEqual([uuid(30), uuid(31)]); expect(value.studentIds).toEqual([uuid(51), uuid(52)]); const published = task(value); published.classes = published.classes.map((item) => ({ ...item, expected: 1 })); published.progress = { ...published.progress, expected: 2 }; expect(() => assertPublishResult({ task: published, replayed: false }, value, uuid(1))).not.toThrow(); published.classes[0]!.expected = 2; published.progress = { ...published.progress, expected: 3 }; expect(() => assertPublishResult({ task: published, replayed: false }, value, uuid(1))).toThrow(); });
  it("发布结果绑定原requestId、业务范围和发布教师", () => { const b = body(); expect(() => assertPublishResult({ task: task(), replayed: false }, b, uuid(1))).not.toThrow(); const wrong = task(); wrong.taskId = uuid(99); expect(() => assertPublishResult({ task: wrong, replayed: false }, b, uuid(1))).toThrow(); expect(() => assertPublishResult({ task: task(), replayed: true }, b, uuid(2))).toThrow(); });
  it("重放可返回结束任务及归档卷，不比较后来改变的纸卷令牌", () => { const t = task(); t.status = "closed"; t.availability = "closed"; t.closedAt = newer; t.paper.status = "archived"; t.paper.updatedAt = newer; expect(() => assertPublishResult({ task: t, replayed: true }, body(), uuid(1))).not.toThrow(); });
  it("未开始与零分独立，收卷不能把未提交伪装有总分", () => { const c = collection(); expect(() => assertCollection(c, task(), { page: 1,pageSize: 20,keyword: "" })).not.toThrow(); c.items[1]!.totalScore = 0; expect(() => assertCollection(c, task(), { page: 1,pageSize: 20,keyword: "" })).toThrow(); });
  it("收卷进度不因表格筛选缩小；scope必须匹配任务班级", () => { const c = collection(); c.items = c.items.slice(0,1); c.total = 1; expect(() => assertCollection(c, task(), { page:1,pageSize:20,keyword:"零分" })).not.toThrow(); c.scope.classId = uuid(77); expect(() => assertCollection(c, task(), { page:1,pageSize:20,keyword:"" })).toThrow(); });
  it("题号、总分与人数不一致的完整DTO仍拒绝", () => { const t = task(); t.questions[0]!.order = 2; expect(() => assertTaskDetail(t)).toThrow(); const p = task(); p.progress.expected = 0; expect(() => assertTaskDetail(p)).toThrow(); });
  it("URL过滤恢复任务和收卷，各自只发送契约字段", () => { expect(taskFilters({ page:"2",pageSize:"50",status:"closed",classId:uuid(30),from:time,to:newer,view:"ignored" })).toMatchObject({ page:2,pageSize:50,status:"closed",classId:uuid(30),from:time,to:newer }); expect(collectionFilters({ page:"3",pageSize:"1",answerStatus:"draft",gradingStatus:"pending",keyword:"001" })).toEqual({ page:3,pageSize:1,answerStatus:"draft",gradingStatus:"pending",keyword:"001" }); });
});
describe("标签页发布恢复记录", () => {
  it("仅按owner恢复，同一标签页换人不读旧请求；原payload与时间完整保留", () => { writePending({ version:2,ownerId:uuid(1),phase:"pending",body:body() }); expect(readPending(uuid(2))).toBeNull(); expect(readPending(uuid(1))?.body).toEqual(body()); clearPending(uuid(1)); expect(readPending(uuid(1))).toBeNull(); });
  it("已确认编号不可与原requestId不一致，损坏记录不作为新发布", () => { expect(() => writePending({ version:2,ownerId:uuid(1),phase:"confirmed",body:body(),taskId:uuid(99) })).toThrow(); store.set(`qingjuan-publish-pending:v1:${uuid(1)}`,"broken"); expect(() => readPending(uuid(1))).toThrow(); });
});
describe("真实任务HTTP", () => {
  it("A38包含精确预览令牌；A39不发送空JSON；5xx不自动重发", async () => {
    setActivePinia(createPinia()); const fetchMock = vi.fn(); vi.stubGlobal("fetch",fetchMock);
    const auth = { authenticated:true,user:{ id:uuid(1),role:"teacher",name:"教师",loginName:"teacher",status:"active",updatedAt:time,identityNumber:null,currentClass:null },csrfToken:"t".repeat(43),serverTime:time,session:{ authenticatedAt:time,lastSeenAt:time,idleExpiresAt:newer,absoluteExpiresAt:newer } };
    fetchMock.mockResolvedValueOnce(new Response(JSON.stringify(auth))); await useLiveSession().refresh(); const api = useTaskApi();
    fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({ error:{ code:"DEPENDENCY_UNAVAILABLE",message:"unknown" } }),{ status:503 })); await expect(api.publish(body())).rejects.toMatchObject({ code:"DEPENDENCY_UNAVAILABLE" }); expect(fetchMock).toHaveBeenCalledTimes(2); expect(JSON.parse(fetchMock.mock.calls[1]![1].body)).toEqual(body());
    fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({ taskId:uuid(20),status:"closed",closedAt:newer }))); await api.close(uuid(20)); const options = fetchMock.mock.calls[2]![1]; expect(options.method).toBe("POST"); expect(options.body).toBeUndefined(); expect(options.headers.has("Content-Type")).toBe(false); expect(options.headers.get("X-CSRF-Token")).toBe("t".repeat(43));
  });
});
