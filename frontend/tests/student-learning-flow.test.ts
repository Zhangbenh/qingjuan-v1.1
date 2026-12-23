import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { effectScope, nextTick, reactive, type EffectScope } from "vue";
import { LiveApiError } from "../src/live/http";
import { clearLearningMemory, learningGeneration, learningIdentity } from "../src/live/learning/memory";
import { studentListTarget } from "../src/live/learning/students/selection-memory";
import { analysisQuery } from "../src/live/learning/students/location";
import type { LearningStudentClassPage, StudentKnowledgePerformance } from "../src/live/learning/students/types";
import { filters, knowledgeResults, studentAnalysis, studentId, studentPage, submission, task, teacherAnswer, time, uuid } from "./student-learning-support";
const ctx = vi.hoisted(() => ({ route: {} as any, session: {} as any, api: {} as any, tasks: {} as any, grading: {} as any, roster: {} as any, catalog: ["数学", "科学"] as string[], replace: vi.fn(), resolve: vi.fn(), push: vi.fn() }));
vi.mock("vue-router", () => ({ useRoute: () => ctx.route, useRouter: () => ({ replace: ctx.replace, resolve: ctx.resolve, push: ctx.push }) }));
vi.mock("../src/live/session", () => ({ useLiveSession: () => ctx.session }));
vi.mock("../src/live/learning/students/api", () => ({ useStudentLearningApi: () => ctx.api }));
vi.mock("../src/live/roster/api", () => ({ useRosterApi: () => ctx.roster }));
vi.mock("../src/live/tasks/api", () => ({ useTaskApi: () => ctx.tasks }));
vi.mock("../src/live/grading/api", () => ({ useGradingApi: () => ctx.grading }));
vi.mock("../src/live/subject-catalog", async () => {
  const { subjects } = await import("../src/live/subjects");
  return { useSubjectCatalog: () => ({ load: async () => { subjects.value = [...ctx.catalog]; }, subjects, loading: { value: false }, error: { value: "" } }) };
});
import { subjects } from "../src/live/subjects";
import { useStudentAnalysis } from "../src/live/learning/students/flow";
import { useStudentList } from "../src/live/learning/students/list-flow";
let scope: EffectScope;
const flush = async () => { for (let i = 0; i < 9; i++) { await Promise.resolve(); await nextTick(); } };
const response = (input = filters) => { const result = studentAnalysis(); result.page = input.page; result.pageSize = input.pageSize; result.scope = { studentId, subject: input.subject, from: input.from, to: input.to }; result.items.forEach(item => item.subject = input.subject); return result; };
function classPage(): LearningStudentClassPage {
  const { items, ...page } = studentPage();
  return {
    ...page,
    subject: "科学",
    groups: [{ class: page.classes[0]!, students: [{ student: items[0]!, recent: { scoreRate: 0, gradedCount: 1, status: "graded" } }] }],
  };
}
beforeEach(() => {
  scope = effectScope(); clearLearningMemory(); learningIdentity(`${uuid(1)}:teacher`);
  ctx.catalog = ["数学", "科学"]; subjects.value = [];
  ctx.route = reactive({ path: `/live/teacher/learning/students/${studentId}`, fullPath: `/live/teacher/learning/students/${studentId}`, params: { studentId }, query: analysisQuery({ ...filters, knowledgeView: "unit", knowledgePage: 1 }) });
  ctx.session = reactive({ principalKey: `${uuid(1)}:teacher`, user: { id: uuid(1), role: "teacher" }, checking: false, error: "", scopeEpoch: 1, workspaceEpoch: 1, state: { serverTime: time } });
  ctx.roster = { listClasses: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 100 }) };
  ctx.api = { analysis: vi.fn().mockImplementation(async (_id, input) => response(input)), list: vi.fn().mockImplementation(async input => ({ ...classPage(), subject: input.subject ?? "科学", page: input.page, pageSize: input.pageSize })) };
  ctx.tasks = { get: vi.fn().mockImplementation(async () => task()) };
  ctx.grading = { submission: vi.fn().mockImplementation(async () => submission()), answer: vi.fn().mockImplementation(async () => ({ ...teacherAnswer(), explanation: "冻存在试卷的解析" })), draft: vi.fn(), discard: vi.fn(), confirm: vi.fn() };
  ctx.replace.mockReset().mockImplementation(async ({ query }) => { ctx.route.query = query; });
  ctx.push.mockReset();
  ctx.resolve.mockReset().mockImplementation(({ path, query }) => ({ fullPath: `${path}?${new URLSearchParams(query)}` }));
});
afterEach(() => { scope.stop(); vi.restoreAllMocks(); });
it("缺少学科时自动选用科学并立即读取分析，学科目录为空才提示选择", async () => {
  ctx.route.query = { returnTo: "/live/teacher/learning/leaderboards?days=30" };
  const f = scope.run(useStudentAnalysis)!; await flush();
  expect(ctx.route.query.subject).toBe("科学");
  expect(ctx.route.query.returnTo).toBe("/live/teacher/learning/leaderboards?days=30");
  expect(ctx.api.analysis).toHaveBeenCalledTimes(1);
  expect(f.error.value).toBe("");
  scope.stop(); scope = effectScope();
  ctx.catalog = []; subjects.value = [];
  ctx.route.query = {};
  const empty = scope.run(useStudentAnalysis)!; await flush();
  expect(ctx.api.analysis).toHaveBeenCalledTimes(1);
  expect(empty.error.value).toContain("学科");
});
it("规范化网址和切换同班学生时保留 returnTo", async () => {
  const returnTo = "/live/teacher/learning/leaderboards?scope=class&days=90";
  ctx.route.query = { subject: "科学", returnTo };
  const f = scope.run(useStudentAnalysis)!; await flush();
  expect(ctx.route.query.returnTo).toBe(returnTo);
  expect(f.location.value.returnTo).toBe(returnTo);
  await f.switchStudent(uuid(901));
  expect(ctx.push).toHaveBeenCalledWith(expect.objectContaining({
    path: `/live/teacher/learning/students/${uuid(901)}`,
    query: expect.objectContaining({ returnTo, subject: "科学", page: "1" }),
  }));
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
it("切换同班学生立即清除旧成绩，迟到响应不能覆盖新学生", async () => {
  const f = scope.run(useStudentAnalysis)!;
  await flush();
  expect(f.data.value?.student.studentId).toBe(studentId);
  let resolveOld!: (value: unknown) => void;
  ctx.api.analysis.mockImplementationOnce(() => new Promise(resolve => { resolveOld = resolve; }));
  void f.load();
  const oldSignal = ctx.api.analysis.mock.lastCall[2] as AbortSignal;
  const nextStudentId = uuid(901);
  const next = response();
  next.student = { ...next.student, studentId: nextStudentId, name: "切换后的同班学生" };
  next.scope.studentId = nextStudentId;
  next.items = next.items.map(item => ({ ...item, student: { ...item.student, studentId: nextStudentId } }));
  ctx.api.analysis.mockResolvedValueOnce(next);
  ctx.route.params.studentId = nextStudentId;
  expect(oldSignal.aborted).toBe(true);
  expect(f.data.value).toBeNull();
  await flush();
  expect(ctx.api.analysis).toHaveBeenLastCalledWith(nextStudentId, filters, expect.any(AbortSignal));
  expect(f.data.value?.student.studentId).toBe(nextStudentId);
  resolveOld(response());
  await flush();
  expect(f.data.value?.student.studentId).toBe(nextStudentId);
  expect(f.error.value).toBe("");
});
it("有效范围读取在途时切为无效范围，取消旧读取且迟到结果不能挂回旧范围", async () => {
  let resolve!: (v: unknown) => void; ctx.api.analysis.mockImplementationOnce(() => new Promise(r => resolve = r)); const f = scope.run(useStudentAnalysis)!; await flush();
  const signal = ctx.api.analysis.mock.calls[0]![2] as AbortSignal; expect(signal.aborted).toBe(false);
  ctx.route.query = { ...ctx.route.query, from: "invalid" }; await flush(); expect(signal.aborted).toBe(true); expect(f.data.value).toBeNull(); expect(f.loading.value).toBe(false); expect(f.error.value).toContain("时间");
  resolve(response()); await flush(); expect(f.data.value).toBeNull(); expect(f.error.value).toContain("时间"); expect(ctx.api.analysis).toHaveBeenCalledTimes(1);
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
it("薄弱考点严格筛选80%以下，低得分率优先且最多展示10个", async () => {
  const eligible = [79.99, 79, 78, 77, 76, 75, 74, 73, 72, 71, 70];
  ctx.api.analysis.mockResolvedValue({ ...response(), ...knowledgeResults([80, 81.6, ...eligible]) });
  const f = scope.run(useStudentAnalysis)!;
  await flush();
  expect(f.reviewFocus.value.map(item => item.rate)).toEqual(eligible.slice(1).reverse());

  ctx.api.analysis.mockResolvedValue({ ...response(), ...knowledgeResults([79.99, 80, 81.6]) });
  await f.load();
  expect(f.reviewFocus.value.map(item => item.rate)).toEqual([79.99]);
});
it("定位近期失分考点保留当前任务页和答卷状态", async () => {
  const filtersOnSecondPage = { ...filters, page: 2, pageSize: 1 };
  const value = { ...response(filtersOnSecondPage), ...knowledgeResults([90]) };
  const loss = { nodeId: uuid(73), lossCount: 1, lostScore: 10 };
  value.total = value.stats.assigned = 2;
  value.recentLossPoints = [loss];
  ctx.route.query = { ...ctx.route.query, page: "2", pageSize: "1" };
  ctx.api.analysis.mockResolvedValue(value);
  const f = scope.run(useStudentAnalysis)!;
  await flush();
  expect(f.reviewFocus.value).toHaveLength(0);
  await f.selectKnowledge(loss.nodeId);
  await flush();
  expect(f.knowledgeNode.value).toBe(loss.nodeId);
  expect(ctx.route.query).toMatchObject({ page: "2", pageSize: "1", knowledgeNode: loss.nodeId });
  expect(ctx.api.analysis).toHaveBeenCalledTimes(1);
  expect(f.inspectorOpen.value).toBe(false);
  expect(ctx.grading.submission).not.toHaveBeenCalled();
});
it("保留旧的知识页定位，联动选择不重读成绩或答卷", async () => {
  const nodes: StudentKnowledgePerformance[] = [{ nodeId: uuid(70), nodeType: "book", parentId: null, name: "冻结册书", sortOrder: 1, scoreSum: 0, fullScoreSum: 5, rate: 0, answerCount: 1, taskCount: 1 }];
  for (let index = 0; index < 22; index++) {
    let parentId = uuid(70);
    for (const [level, nodeType] of (["unit", "lesson", "point"] as const).entries()) {
      const nodeId = uuid(100 + index * 3 + level);
      nodes.push({ nodeId, nodeType, parentId, name: nodeType + (index + 1), sortOrder: index + 1, scoreSum: 0, fullScoreSum: 5, rate: 0, answerCount: 1, taskCount: 1 });
      parentId = nodeId;
    }
  }
  ctx.api.analysis.mockImplementation(async (_id: string, input: typeof filters) => {
    const value = response(input);
    value.total = value.stats.assigned = 60;
    value.knowledge = nodes;
    value.knowledgeCoverage = { gradedAnswers: 1, classifiedAnswers: 1, unclassifiedAnswers: 0, unclassifiedTasks: 0 };
    return value;
  });
  ctx.route.query = { ...ctx.route.query, page: "2", pageSize: "50", knowledgeView: "lesson", knowledgePage: "2" };
  const f = scope.run(useStudentAnalysis)!;
  await flush();
  expect(f.knowledgeNode.value).toBe(uuid(161));
  await f.openSubmission(f.data.value!.items[0]!);
  await flush();
  const reads = ctx.api.analysis.mock.calls.length, inspectorReads = ctx.grading.answer.mock.calls.length;
  await f.selectKnowledge(uuid(102));
  await flush();
  expect(f.knowledgeNode.value).toBe(uuid(102));
  expect(ctx.route.query).toMatchObject({ page: "2", knowledgeNode: uuid(102), answerId: uuid(61) });
  expect(ctx.api.analysis).toHaveBeenCalledTimes(reads);
  expect(ctx.grading.answer).toHaveBeenCalledTimes(inspectorReads);
  expect(f.answer.value?.explanation).toBe("冻存在试卷的解析");
  expect(f.gradingTarget()?.query.studentAnalysisReturn).toContain("knowledgeNode=" + uuid(102));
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
  ctx.grading.answer.mockImplementation(async () => { const a = teacherAnswer(); a.student = { ...a.student, studentId: uuid(99) }; return { ...a, explanation: "" }; }); await f.chooseAnswer(uuid(61)); await flush(); expect(f.answer.value).toBeNull(); expect(f.answerError.value).not.toBe("");
});
it("分页或范围改变关闭核查，已提交名单不由未提交草稿替代", async () => {
  const f = scope.run(useStudentAnalysis)!; await flush(); await f.openSubmission(f.data.value!.items[0]!); await flush(); expect(f.inspectorOpen.value).toBe(true);
  await f.page(1, 50); await flush(); expect(f.inspectorOpen.value).toBe(false); expect(f.answer.value).toBeNull(); expect(ctx.api.analysis.mock.lastCall?.[1].pageSize).toBe(50);
});
it("明细翻页加载时保留近期成绩，并阻止打开旧页答卷", async () => {
  const f = scope.run(useStudentAnalysis)!;
  await flush();
  const oldPage = f.data.value!;
  let resolve!: (value: unknown) => void;
  ctx.api.analysis.mockImplementationOnce(() => new Promise(done => resolve = done));
  await f.page(2, 1);
  await flush();
  expect(f.data.value).toBe(oldPage);
  expect(f.trend.value).toEqual(oldPage.recent.items);
  expect(f.taskPageMatches.value).toBe(false);
  await f.openSubmission(oldPage.items[0]!);
  expect(f.inspectorOpen.value).toBe(false);
  const nextPage = response({ ...filters, page: 2, pageSize: 1 });
  nextPage.total = nextPage.stats.assigned = 2;
  resolve(nextPage);
  await flush();
  expect(f.taskPageMatches.value).toBe(true);
  expect(f.trend.value).toEqual(oldPage.recent.items);
});
it("从试卷分析进入时保留返回地址，切同班学生和阅卷回链都不丢掉这张卷", async () => {
  const paperTask = uuid(20);
  const paperReturn = `/live/teacher/tasks/${paperTask}/analysis?scoreSort=score_asc`;
  ctx.route.query = { ...ctx.route.query, paperReturn, paperTitle: "期中科学卷" };
  const f = scope.run(useStudentAnalysis)!;
  await flush();
  expect(f.paperReturn.value).toBe(paperReturn);
  expect(f.paperTitle.value).toBe("期中科学卷");
  expect(ctx.api.analysis.mock.calls[0]![1]).not.toHaveProperty("paperReturn");
  expect(ctx.api.analysis.mock.calls[0]![1]).not.toHaveProperty("paperTitle");
  await f.switchStudent(uuid(901));
  expect(ctx.push).toHaveBeenCalledWith(expect.objectContaining({
    path: `/live/teacher/learning/students/${uuid(901)}`,
    query: expect.objectContaining({ paperReturn, paperTitle: "期中科学卷", subject: "科学", page: "1" }),
  }));
  const target = f.gradingTarget();
  expect(target).toBeNull();
  await f.openSubmission(f.data.value!.items[0]!);
  await flush();
  expect(f.gradingTarget()?.query.studentAnalysisReturn).toContain("paperReturn=");
  expect(f.gradingTarget()?.query.studentAnalysisReturn).toContain("paperTitle=");
});
it("学生选择列表通过已应用范围保留返回位置，换人或学习区代次变化不恢复旧筛选", async () => {
  ctx.route.query = { keyword: "001", classId: uuid(30), subject: "数学", page: "1", pageSize: "50" }; const f = scope.run(useStudentList)!; await flush();
  expect(studentListTarget(ctx.session.principalKey).query).toMatchObject({ keyword: "001", classId: uuid(30), subject: "数学", pageSize: "50" });
  const target = f.target(f.data.value!.groups[0]!.students[0]!.student); expect(target.query.subject).toBe("数学"); expect(target.query.from).toBeDefined(); f.form.keyword = "未查询"; expect(studentListTarget(ctx.session.principalKey).query.keyword).toBe("001");
  const oldGeneration = learningGeneration(); clearLearningMemory(); learningIdentity(`${uuid(1)}:teacher`); expect(learningGeneration()).toBeGreaterThan(oldGeneration); expect(studentListTarget(ctx.session.principalKey).query).toEqual({}); expect(studentListTarget(`${uuid(2)}:teacher`).query).toEqual({});
});
it("无近期成绩仍能按班级学科进入个人分析，无可用学科时留待选择", async () => {
  ctx.route.query = {};
  const value = classPage();
  const card = value.groups[0]!.students[0]!;
  Object.assign(card.student, { lastSubject: null, lastTaskAt: null, historicalClass: null });
  card.recent = { scoreRate: null, gradedCount: 0, status: "no_task" };
  ctx.api.list.mockResolvedValue(value);
  const f = scope.run(useStudentList)!;
  await flush();
  expect(f.target(f.data.value!.groups[0]!.students[0]!.student).query.subject).toBe("科学");
  ctx.api.list.mockResolvedValue({ ...value, subject: null, subjects: [] });
  await f.load();
  expect(f.target(f.data.value!.groups[0]!.students[0]!.student).query.subject).toBeUndefined();
});
it("学生列表同人核验保留尚未应用的查询，换人清空迟到列表", async () => {
  ctx.route.query = {}; const f = scope.run(useStudentList)!; await flush(); f.form.keyword = "尚未应用"; ctx.session.checking = true; ctx.session.scopeEpoch++; await flush(); ctx.session.checking = false; await flush(); expect(f.form.keyword).toBe("尚未应用");
  let resolve!: (v: unknown) => void; ctx.api.list.mockImplementation(() => new Promise(r => resolve = r)); void f.load(); await flush(); ctx.session.principalKey = `${uuid(2)}:teacher`; ctx.session.workspaceEpoch++; await flush(); resolve(classPage()); await flush(); expect(f.data.value).toBeNull();
});
it("名单翻页请求新页，读取过程中清除旧页行但不把新页码改回第一页", async () => {
  ctx.route.query = {}; ctx.api.list.mockImplementation(async (input: { page: number; pageSize: number }) => ({ ...classPage(), total: 25, page: input.page, pageSize: input.pageSize }));
  const f = scope.run(useStudentList)!; await flush(); expect(f.data.value?.page).toBe(1);
  let resolve!: (v: unknown) => void; ctx.api.list.mockImplementation(() => new Promise(r => resolve = r)); await f.page(2); await flush();
  expect(f.data.value).toBeNull(); expect(f.filters.value.page).toBe(2); expect(ctx.api.list.mock.lastCall?.[0].page).toBe(2);
  resolve({ ...classPage(), total: 25, page: 2 }); await flush(); expect(f.data.value?.page).toBe(2); expect(f.filters.value.page).toBe(2);
});
