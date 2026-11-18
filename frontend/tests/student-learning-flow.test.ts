import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { effectScope, nextTick, reactive, type EffectScope } from "vue";
import { LiveApiError } from "../src/live/http";
import { clearLearningMemory, learningGeneration, learningIdentity } from "../src/live/learning/memory";
import { studentListTarget } from "../src/live/learning/students/selection-memory";
import { analysisQuery } from "../src/live/learning/students/location";
import type { StudentKnowledgePerformance } from "../src/live/learning/students/types";
import { filters, studentAnalysis, studentId, studentPage, submission, task, teacherAnswer, time, uuid } from "./student-learning-support";
const ctx = vi.hoisted(() => ({ route: {} as any, session: {} as any, api: {} as any, tasks: {} as any, grading: {} as any, replace: vi.fn(), resolve: vi.fn() }));
vi.mock("vue-router", () => ({ useRoute: () => ctx.route, useRouter: () => ({ replace: ctx.replace, resolve: ctx.resolve }) }));
vi.mock("../src/live/session", () => ({ useLiveSession: () => ctx.session }));
vi.mock("../src/live/learning/students/api", () => ({ useStudentLearningApi: () => ctx.api }));
vi.mock("../src/live/tasks/api", () => ({ useTaskApi: () => ctx.tasks }));
vi.mock("../src/live/grading/api", () => ({ useGradingApi: () => ctx.grading }));
import { useStudentAnalysis } from "../src/live/learning/students/flow";
import { useStudentList } from "../src/live/learning/students/list-flow";
let scope: EffectScope;
const flush = async () => { for (let i = 0; i < 9; i++) { await Promise.resolve(); await nextTick(); } };
const response = (input = filters) => { const result = studentAnalysis(); result.page = input.page; result.pageSize = input.pageSize; result.scope = { studentId, subject: input.subject, from: input.from, to: input.to }; result.items.forEach(item => item.subject = input.subject); return result; };
beforeEach(() => {
  scope = effectScope(); clearLearningMemory(); learningIdentity(`${uuid(1)}:teacher`);
  ctx.route = reactive({ path: `/live/teacher/learning/students/${studentId}`, params: { studentId }, query: analysisQuery({ ...filters, knowledgeView: "unit", knowledgePage: 1 }) });
  ctx.session = reactive({ principalKey: `${uuid(1)}:teacher`, user: { id: uuid(1), role: "teacher" }, checking: false, error: "", scopeEpoch: 1, workspaceEpoch: 1, state: { serverTime: time } });
  ctx.api = { analysis: vi.fn().mockImplementation(async (_id, input) => response(input)), list: vi.fn().mockImplementation(async input => ({ ...studentPage(), page: input.page, pageSize: input.pageSize })) };
  ctx.tasks = { get: vi.fn().mockImplementation(async () => task()) };
  ctx.grading = { submission: vi.fn().mockImplementation(async () => submission()), answer: vi.fn().mockImplementation(async () => teacherAnswer()), draft: vi.fn(), discard: vi.fn(), confirm: vi.fn() };
  ctx.replace.mockReset().mockImplementation(async ({ query }) => { ctx.route.query = query; });
  ctx.resolve.mockReset().mockImplementation(({ path, query }) => ({ fullPath: `${path}?${new URLSearchParams(query)}` }));
});
afterEach(() => { scope.stop(); vi.restoreAllMocks(); });
it("缺少学科时停留可编辑范围，不猜测也不调用A68；默认日期规范化进入网址", async () => {
  ctx.route.query = {}; const f = scope.run(useStudentAnalysis)!; await flush(); expect(ctx.api.analysis).not.toHaveBeenCalled(); expect(f.error.value).toContain("学科");
  f.form.subject = "科学"; await f.search(); await flush(); expect(ctx.route.query.from).toBeDefined(); expect(ctx.route.query.to).toBeDefined(); expect(ctx.api.analysis).toHaveBeenCalledTimes(1);
});
it("同范围刷新失败保留计算时间，改变学科范围失败不混用旧结果", async () => {
  const f = scope.run(useStudentAnalysis)!; await flush(); const old = f.data.value;
  ctx.api.analysis.mockRejectedValue(new LiveApiError(503, "DEPENDENCY_UNAVAILABLE", "失败")); await f.load(); expect(f.data.value).toBe(old); expect(f.error.value).toContain("服务暂时不可用");
  f.form.subject = "数学"; await f.search(); await flush(); expect(f.data.value).toBeNull(); expect(f.error.value).toContain("服务暂时不可用");
});
it("同人核验保留筛选输入和旧结果，核验完成重读，换身份清空并拒绝迟到响应", async () => {
  const f = scope.run(useStudentAnalysis)!; await flush(); f.form.subject = "尚未应用的学科"; const old = f.data.value, reads = ctx.api.analysis.mock.calls.length;
  ctx.session.checking = true; ctx.session.scopeEpoch++; await flush(); expect(f.data.value).toBe(old); expect(f.form.subject).toBe("尚未应用的学科"); expect(ctx.api.analysis).toHaveBeenCalledTimes(reads);
  ctx.session.checking = false; await flush(); expect(ctx.api.analysis).toHaveBeenCalledTimes(reads + 1); expect(f.form.subject).toBe("尚未应用的学科");
  let resolve!: (v: unknown) => void; ctx.api.analysis.mockImplementation(() => new Promise(r => resolve = r)); void f.load(); await flush(); ctx.session.workspaceEpoch++; ctx.session.principalKey = null; ctx.session.user = null; await flush(); resolve(response()); await flush(); expect(f.data.value).toBeNull(); expect(f.answer.value).toBeNull();
});
it("快速切换学科的迟到响应不能覆盖新范围", async () => {
  let resolve!: (v: unknown) => void; ctx.api.analysis.mockImplementationOnce(() => new Promise(r => resolve = r)); const f = scope.run(useStudentAnalysis)!; await flush();
  f.form.subject = "数学"; await f.search(); await flush(); expect(f.data.value?.scope.subject).toBe("数学"); resolve(response()); await flush(); expect(f.data.value?.scope.subject).toBe("数学");
});
it("有效范围读取在途时切为无效范围，取消旧读取且迟到结果不能挂回旧范围", async () => {
  let resolve!: (v: unknown) => void; ctx.api.analysis.mockImplementationOnce(() => new Promise(r => resolve = r)); const f = scope.run(useStudentAnalysis)!; await flush();
  const signal = ctx.api.analysis.mock.calls[0]![2] as AbortSignal; expect(signal.aborted).toBe(false);
  ctx.route.query = { ...ctx.route.query, subject: "" }; await flush(); expect(signal.aborted).toBe(true); expect(f.data.value).toBeNull(); expect(f.loading.value).toBe(false); expect(f.error.value).toContain("学科");
  resolve(response()); await flush(); expect(f.data.value).toBeNull(); expect(f.error.value).toContain("学科"); expect(ctx.api.analysis).toHaveBeenCalledTimes(1);
});
it("新范围规范化网址等待期间已取消旧请求，旧响应不能短暂显示在新范围", async () => {
  let resolve!: (v: unknown) => void; ctx.api.analysis.mockImplementationOnce(() => new Promise(r => resolve = r)); const f = scope.run(useStudentAnalysis)!; await flush();
  const signal = ctx.api.analysis.mock.calls[0]![2] as AbortSignal;
  let completeNavigation!: () => void; ctx.replace.mockImplementationOnce(({ query }) => new Promise<void>(done => { completeNavigation = () => { ctx.route.query = query; done(); }; }));
  ctx.route.query = { subject: "数学", from: filters.from, to: filters.to }; await flush(); expect(signal.aborted).toBe(true); expect(f.data.value).toBeNull();
  resolve(response()); await flush(); expect(f.data.value).toBeNull(); expect(ctx.api.analysis).toHaveBeenCalledTimes(1);
  completeNavigation(); await flush(); expect(f.data.value?.scope.subject).toBe("数学");
});
it("只读答卷按需核对A37/A42/A43，切知识点组不重复A68，完全不写评分", async () => {
  const f = scope.run(useStudentAnalysis)!; await flush(); const reads = ctx.api.analysis.mock.calls.length;
  await f.openSubmission(f.data.value!.items[0]!); await flush(); expect(f.answer.value?.score).toBe(0); expect(f.answer.value?.gradingDraft?.score).toBe(2); expect(ctx.tasks.get).toHaveBeenCalledTimes(1); expect(ctx.grading.submission).toHaveBeenCalledTimes(1); expect(ctx.grading.answer).toHaveBeenCalledTimes(1);
  await f.navigate({ knowledgePage: 2 }); await flush(); expect(ctx.api.analysis).toHaveBeenCalledTimes(reads); expect(ctx.grading.draft).not.toHaveBeenCalled(); expect(ctx.grading.discard).not.toHaveBeenCalled(); expect(ctx.grading.confirm).not.toHaveBeenCalled();
  const target = f.gradingTarget(); expect(target?.query).toMatchObject({ taskStudentId: uuid(41), answerId: uuid(61), mode: "student", reviewStatus: "all" }); expect(target?.query.studentAnalysisReturn).toContain(`/learning/students/${studentId}?`); expect(target?.query.studentAnalysisReturn).toContain(`taskId=${uuid(20)}`); expect(target?.query).not.toHaveProperty("analysisReturn");
});
it("先按单元、课时、知识点层次过滤再分页，切视图只改工作位置并保留核查", async () => {
  const nodes: StudentKnowledgePerformance[] = [{ nodeId: uuid(70), nodeType: "book", parentId: null, name: "冻结册书", sortOrder: 1, scoreSum: 0, fullScoreSum: 5, rate: 0, answerCount: 1, taskCount: 1 }];
  for (let index = 0; index < 22; index++) {
    let parentId = uuid(70);
    for (const [level, nodeType] of (["unit", "lesson", "point"] as const).entries()) {
      const nodeId = uuid(100 + index * 3 + level);
      nodes.push({ nodeId, nodeType, parentId, name: `${nodeType}${index + 1}`, sortOrder: index + 1, scoreSum: 0, fullScoreSum: 5, rate: 0, answerCount: 1, taskCount: 1 }); parentId = nodeId;
    }
  }
  ctx.api.analysis.mockImplementation(async (_id: string, input: typeof filters) => {
    const value = response(input); value.total = value.stats.assigned = 60; value.knowledge = nodes; value.knowledgeCoverage = { gradedAnswers: 1, classifiedAnswers: 1, unclassifiedAnswers: 0, unclassifiedTasks: 0 }; return value;
  });
  ctx.route.query = { ...ctx.route.query, page: "2", pageSize: "50" };
  const f = scope.run(useStudentAnalysis)!; await flush();
  expect(f.visibleKnowledge.value).toHaveLength(20); expect(f.visibleKnowledge.value.every(node => node.nodeType === "unit")).toBe(true); expect(f.knowledgePages.value).toBe(2);
  await f.openSubmission(f.data.value!.items[0]!); await flush(); await f.navigate({ knowledgePage: 2 }); await flush();
  expect(f.visibleKnowledge.value.map(node => node.name)).toEqual(["unit21", "unit22"]);
  const reads = ctx.api.analysis.mock.calls.length, inspectorReads = ctx.grading.answer.mock.calls.length;
  const scopeBefore = { subject: ctx.route.query.subject, from: ctx.route.query.from, to: ctx.route.query.to, page: ctx.route.query.page, pageSize: ctx.route.query.pageSize, taskId: ctx.route.query.taskId, answerId: ctx.route.query.answerId };
  await f.changeKnowledgeView("lesson"); await flush();
  expect(ctx.route.query).toMatchObject({ ...scopeBefore, knowledgeView: "lesson", knowledgePage: "1" });
  expect(f.visibleKnowledge.value.map(node => node.name)).toEqual(Array.from({ length: 20 }, (_, index) => `lesson${index + 1}`));
  expect(f.knowledgePages.value).toBe(2); expect(ctx.api.analysis).toHaveBeenCalledTimes(reads); expect(ctx.grading.answer).toHaveBeenCalledTimes(inspectorReads); expect(f.answer.value?.answerId).toBe(uuid(61));
  await f.navigate({ knowledgePage: 2 }); await flush(); await f.changeKnowledgeView("point"); await flush();
  expect(ctx.route.query.knowledgePage).toBe("1"); expect(f.visibleKnowledge.value.every(node => node.nodeType === "point")).toBe(true); expect(ctx.api.analysis).toHaveBeenCalledTimes(reads);
  await f.navigate({ knowledgePage: 2 }); await flush();
  expect(f.gradingTarget()?.query.studentAnalysisReturn).toContain("knowledgeView=point"); expect(f.gradingTarget()?.query.studentAnalysisReturn).toContain("knowledgePage=2");
});
it("刷新后恢复课时视图和知识页，不把定位字段发往A68", async () => {
  ctx.route.query = { ...ctx.route.query, knowledgeView: "lesson", knowledgePage: "3" };
  const f = scope.run(useStudentAnalysis)!; await flush();
  expect(f.location.value).toMatchObject({ knowledgeView: "lesson", knowledgePage: 3 });
  expect(ctx.api.analysis).toHaveBeenCalledTimes(1); expect(ctx.api.analysis.mock.calls[0]![1]).toEqual(filters);
});
it("拒绝当前页外深链和学生身份不符的答卷，不盲取单题", async () => {
  ctx.route.query.taskId = uuid(99); const f = scope.run(useStudentAnalysis)!; await flush(); expect(ctx.tasks.get).not.toHaveBeenCalled(); expect(f.answerError.value).toContain("当前任务页");
  ctx.grading.submission.mockImplementation(async () => { const s = submission(); s.student = { ...s.student, studentId: uuid(99) }; s.answers[0]!.student = s.student; return s; });
  await f.openSubmission(f.data.value!.items[0]!); await flush(); expect(ctx.grading.answer).not.toHaveBeenCalled(); expect(f.answer.value).toBeNull(); expect(f.answerError.value).not.toBe("");
});
it("未知答案编号和其他学生的迟到答案不能显示", async () => {
  ctx.route.query.taskId = uuid(20); ctx.route.query.answerId = uuid(99); const f = scope.run(useStudentAnalysis)!; await flush(); expect(ctx.grading.answer).not.toHaveBeenCalled(); expect(f.answerError.value).toContain("不属于");
  ctx.grading.answer.mockImplementation(async () => { const a = teacherAnswer(); a.student = { ...a.student, studentId: uuid(99) }; return a; }); await f.chooseAnswer(uuid(61)); await flush(); expect(f.answer.value).toBeNull(); expect(f.answerError.value).not.toBe("");
});
it("分页或范围改变关闭核查，已提交名单不由未提交草稿替代", async () => {
  const f = scope.run(useStudentAnalysis)!; await flush(); await f.openSubmission(f.data.value!.items[0]!); await flush(); expect(f.inspectorOpen.value).toBe(true);
  await f.page(1, 50); await flush(); expect(f.inspectorOpen.value).toBe(false); expect(f.answer.value).toBeNull(); expect(ctx.api.analysis.mock.lastCall?.[1].pageSize).toBe(50);
});
it("学生选择列表通过已应用范围保留返回位置，换人或学习区代次变化不恢复旧筛选", async () => {
  ctx.route.query = { keyword: "001", classId: uuid(30), page: "1", pageSize: "50" }; const f = scope.run(useStudentList)!; await flush();
  expect(studentListTarget(ctx.session.principalKey).query).toMatchObject({ keyword: "001", classId: uuid(30), pageSize: "50" });
  const target = f.target(f.data.value!.items[0]!); expect(target.query.subject).toBe("科学"); expect(target.query.from).toBeDefined(); f.form.keyword = "未查询"; expect(studentListTarget(ctx.session.principalKey).query.keyword).toBe("001");
  const oldGeneration = learningGeneration(); clearLearningMemory(); learningIdentity(`${uuid(1)}:teacher`); expect(learningGeneration()).toBeGreaterThan(oldGeneration); expect(studentListTarget(ctx.session.principalKey).query).toEqual({}); expect(studentListTarget(`${uuid(2)}:teacher`).query).toEqual({});
});
it("选择无本人任务学生时仅唯一历史学科可默认，多学科不猜测", async () => {
  ctx.route.query = {}; ctx.api.list.mockImplementation(async () => { const value = studentPage(); value.items[0]!.lastSubject = null; value.items[0]!.lastTaskAt = null; value.items[0]!.historicalClass = null; value.subjects = ["科学", "数学"]; return value; }); const f = scope.run(useStudentList)!; await flush(); expect(f.target(f.data.value!.items[0]!).query.subject).toBeUndefined();
  ctx.api.list.mockImplementation(async () => { const value = studentPage(); value.items[0]!.lastSubject = null; value.items[0]!.lastTaskAt = null; value.items[0]!.historicalClass = null; value.subjects = ["科学"]; return value; }); await f.load(); expect(f.target(f.data.value!.items[0]!).query.subject).toBe("科学");
});
it("学生列表同人核验保留尚未应用的查询，换人清空迟到列表", async () => {
  ctx.route.query = {}; const f = scope.run(useStudentList)!; await flush(); f.form.keyword = "尚未应用"; ctx.session.checking = true; ctx.session.scopeEpoch++; await flush(); ctx.session.checking = false; await flush(); expect(f.form.keyword).toBe("尚未应用");
  let resolve!: (v: unknown) => void; ctx.api.list.mockImplementation(() => new Promise(r => resolve = r)); void f.load(); await flush(); ctx.session.principalKey = `${uuid(2)}:teacher`; ctx.session.workspaceEpoch++; await flush(); resolve(studentPage()); await flush(); expect(f.data.value).toBeNull();
});
it("名单翻页请求新页，读取过程中清除旧页行但不把新页码改回第一页", async () => {
  ctx.route.query = {}; ctx.api.list.mockImplementation(async (input: { page: number; pageSize: number }) => ({ ...studentPage(), total: 25, page: input.page, pageSize: input.pageSize }));
  const f = scope.run(useStudentList)!; await flush(); expect(f.data.value?.page).toBe(1);
  let resolve!: (v: unknown) => void; ctx.api.list.mockImplementation(() => new Promise(r => resolve = r)); await f.page(2); await flush();
  expect(f.data.value).toBeNull(); expect(f.filters.value.page).toBe(2); expect(ctx.api.list.mock.lastCall?.[0].page).toBe(2);
  resolve({ ...studentPage(), total: 25, page: 2 }); await flush(); expect(f.data.value?.page).toBe(2); expect(f.filters.value.page).toBe(2);
});
