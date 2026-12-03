import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { effectScope, nextTick, reactive, shallowRef, type EffectScope } from "vue";
import { LiveApiError } from "../src/live/http";
import { analysis, results, task, time, uuid } from "./analytics-support";
import { paper } from "./task-support";
import type { AnalysisLocation } from "../src/live/analytics/types";
import type { TeacherAnswer } from "../src/live/grading/types";
const ctx = vi.hoisted(() => ({ route: {} as any, session: {} as any, api: {} as any, grading: {} as any, papers: {} as any, task: {} as any, replace: vi.fn(), resolve: vi.fn() }));
vi.mock("vue-router", () => ({ useRoute: () => ctx.route, useRouter: () => ({ replace: ctx.replace, resolve: ctx.resolve }) }));
vi.mock("../src/live/session", () => ({ useLiveSession: () => ctx.session }));
vi.mock("../src/live/tasks/detail-flow", () => ({ useTaskContext: () => ({ task: ctx.task }) }));
vi.mock("../src/live/analytics/api", () => ({ useAnalyticsApi: () => ctx.api }));
vi.mock("../src/live/grading/api", () => ({ useGradingApi: () => ctx.grading }));
vi.mock("../src/live/papers/api", () => ({ usePaperApi: () => ctx.papers }));
import { useAnalytics } from "../src/live/analytics/flow";
let scope: EffectScope;
const flush = async () => { for (let i = 0; i < 5; i++) { await Promise.resolve(); await nextTick(); } };
function answer(): TeacherAnswer & { explanation: string } { const row = results().items[0]!; return { taskId: uuid(20), answerId: uuid(61), taskStudentId: row.taskStudentId, paperItemId: uuid(11), student: Object.fromEntries(Object.entries(row.student).reverse()) as typeof row.student, order: 1, question: { questionType: "essay", subject: "科学", stem: [{ type: "text", text: "题干" }], options: [], blankCount: 0, referenceAnswer: "参考", rubric: "依据证据", knowledgePointIds: [], knowledgeTags: [] }, explanation: "结合观察证据推理", fullScore: 5, answerContent: "", version: 3, score: 0, comment: "已确认零分", gradedBy: uuid(1), gradedAt: time, gradingSource: "teacher", gradingDraft: { score: 1, comment: "已有草稿", authorId: uuid(1), savedAt: time }, updatedAt: time }; }
const unavailable = () => new LiveApiError(503, "DEPENDENCY_UNAVAILABLE", "连接失败");
const resultReads = () => ctx.api.results.mock.calls.map(([, { page, pageSize }]: [string, AnalysisLocation]) => [page, pageSize]);
beforeEach(() => {
  vi.spyOn(console, "warn").mockImplementation(() => {}); scope = effectScope(); ctx.task = shallowRef(task()); ctx.route = reactive({ query: {} });
  ctx.session = reactive({ user: { id: uuid(1) }, checking: false, error: "", scopeEpoch: 1, workspaceEpoch: 1 });
  ctx.api = {
    analysis: vi.fn(async (_taskId: string, { classId }: AnalysisLocation) => {
      const data = analysis();
      return { ...data, scope: { ...data.scope, classId: classId ?? null } };
    }),
    results: vi.fn(async (_taskId: string, { classId, page, pageSize }: AnalysisLocation) => {
      const data = results();
      const start = (page - 1) * pageSize;
      return { ...data, scope: { ...data.scope, classId: classId ?? null }, page, pageSize, items: data.items.slice(start, start + pageSize) };
    }),
  };
  ctx.grading = { answer: vi.fn(async () => answer()), draft: vi.fn(), discard: vi.fn(), confirm: vi.fn() };
  ctx.papers = { get: vi.fn(async () => paper("locked")) };
  ctx.replace.mockReset().mockImplementation(async ({ query }) => { ctx.route.query = query; }); ctx.resolve.mockReset().mockImplementation(({ path, query }) => ({ fullPath: `${path}?${new URLSearchParams(query)}` }));
});
afterEach(() => { scope.stop(); vi.useRealTimers(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

it("同范围刷新失败各自保留数据与计算时间，换班失败清除旧数据", async () => {
  const f = scope.run(useAnalytics)!;
  await flush();
  const overview = f.overview.value, page = f.results.value;
  expect(overview?.asOf).toBe(time);
  expect(page?.asOf).toBe(time);

  ctx.api.analysis.mockRejectedValue(unavailable());
  await f.load();
  expect(f.overview.value).toBe(overview);
  expect(f.results.value).not.toBe(page);
  expect(f.failures.value).toEqual([
    expect.objectContaining({ section: "得分分布与逐题表现", asOf: time, message: expect.stringContaining("服务暂时不可用") }),
  ]);

  const latestPage = f.results.value, details = f.details.value;
  ctx.api.results.mockRejectedValue(unavailable());
  await f.load();
  expect(f.overview.value).toBe(overview);
  expect(f.results.value).toBe(latestPage);
  expect(f.details.value?.items).toEqual(details?.items);
  expect(f.detailError.value).toContain("服务暂时不可用");
  expect(f.failures.value).toContainEqual(expect.objectContaining({
    section: "学生得分", asOf: time, message: expect.stringContaining("服务暂时不可用"),
  }));
  await f.changeClass(uuid(30));
  await flush();
  expect(f.overview.value).toBeNull();
  expect(f.results.value).toBeNull();
  expect(f.details.value).toBeNull();
  expect(f.failures.value).toHaveLength(2);
  expect(f.failures.value.every(failure => !failure.asOf)).toBe(true);
});

it("打开核查不重复读取，得分率滚动追加且保留成绩明细", async () => {
  ctx.route.query = { pageSize: "1" };
  const f = scope.run(useAnalytics)!;
  await flush();
  expect(ctx.api.analysis).toHaveBeenCalledTimes(1);
  expect(resultReads()).toEqual(expect.arrayContaining([[1, 1], [1, 50]]));
  expect(resultReads()).toHaveLength(2);
  const overview = f.overview.value;
  const details = f.details.value;
  expect(details?.items).toHaveLength(2);
  await f.loadMoreDetails();
  await flush();
  expect(resultReads()).toHaveLength(2);
  const row = f.results.value!.items[0]!;
  await f.openAnswer(row, row.cells[0]!);
  await flush();
  expect(f.answer.value?.score).toBe(0);
  expect(f.answer.value?.gradingDraft?.score).toBe(1);
  expect(f.answer.value?.explanation).toBe("结合观察证据推理");
  expect(ctx.grading.answer).toHaveBeenCalledTimes(1);
  expect(ctx.grading.draft).not.toHaveBeenCalled();
  expect(ctx.grading.discard).not.toHaveBeenCalled();
  expect(ctx.grading.confirm).not.toHaveBeenCalled();

  await f.navigate({ questionSort: "rate_asc" });
  await flush();
  expect(ctx.api.analysis).toHaveBeenCalledTimes(1);
  expect(resultReads()).toHaveLength(2);
  await f.navigate({ answerId: undefined });
  await f.loadMoreScores();
  await flush();
  expect(ctx.api.analysis).toHaveBeenCalledTimes(1);
  expect(resultReads()).toHaveLength(3);
  expect(resultReads().at(-1)).toEqual([2, 1]);
  expect(f.overview.value).toBe(overview);
  expect(f.details.value).toBe(details);
  expect(f.results.value?.items.map(row => row.taskStudentId)).toEqual([uuid(41), uuid(42)]);
  expect(f.answer.value).toBeNull();
});

it("学生得分率和成绩明细分别以新的排序重新读取首批，逐题排序只更新当前数据", async () => {
  const f = scope.run(useAnalytics)!;
  await flush();
  const overview = f.overview.value, details = f.details.value;
  ctx.api.results.mockClear();
  await f.navigate({ scoreSort: "score_asc" });
  await flush();
  expect(ctx.api.results).toHaveBeenCalledExactlyOnceWith(uuid(20), expect.objectContaining({
    page: 1, pageSize: 20, sort: "score_asc",
  }), expect.any(AbortSignal));
  expect(f.details.value).toBe(details);

  const scores = f.results.value;
  ctx.api.results.mockClear();
  await f.navigate({ detailSort: "score_desc" });
  await flush();
  expect(ctx.api.results).toHaveBeenCalledExactlyOnceWith(uuid(20), expect.objectContaining({
    page: 1, pageSize: 50, sort: "score_desc",
  }), expect.any(AbortSignal));
  expect(f.results.value).toBe(scores);
  ctx.api.results.mockClear();
  await f.navigate({ questionSort: "rate_desc" });
  await flush();
  expect(ctx.api.results).not.toHaveBeenCalled();
  expect(ctx.api.analysis).toHaveBeenCalledTimes(1);
  expect(f.overview.value).toBe(overview);
});

it("快速改排序时保留已显示内容，只应用最后一次读取", async () => {
  const f = scope.run(useAnalytics)!;
  await flush();
  const previous = f.results.value;
  let finish!: (packet: ReturnType<typeof results>) => void;
  ctx.api.results.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  await f.navigate({ scoreSort: "score_asc" });
  expect(f.results.value).toBe(previous);
  expect(f.scoresCurrent.value).toBe(false);
  const previousRow = previous!.items[0]!;
  await f.openAnswer(previousRow, previousRow.cells[0]!);
  expect(f.location.value.answerId).toBeUndefined();
  const obsoleteSignal = ctx.api.results.mock.lastCall[2] as AbortSignal;

  await f.navigate({ scoreSort: "score_desc" });
  await flush();
  expect(obsoleteSignal.aborted).toBe(true);
  const current = f.results.value;
  expect(current).not.toBe(previous);
  expect(f.scoresCurrent.value).toBe(true);
  finish({ ...results(), asOf: "2026-11-30T12:00:00Z" });
  await flush();
  expect(f.results.value).toBe(current);
});

it("自动刷新失败保留内容，隐藏时暂停并在恢复可见时补读", async () => {
  vi.useFakeTimers();
  const tab = Object.assign(new EventTarget(), { visibilityState: "visible" });
  vi.stubGlobal("document", tab);
  const f = scope.run(useAnalytics)!;
  await flush();
  const previous = f.overview.value;
  ctx.api.analysis.mockRejectedValueOnce(unavailable());
  await vi.advanceTimersByTimeAsync(15_000);
  expect(ctx.api.analysis).toHaveBeenCalledTimes(2);
  expect(f.overview.value).toBe(previous);
  expect(f.failures.value).toEqual([]);

  tab.visibilityState = "hidden";
  tab.dispatchEvent(new Event("visibilitychange"));
  await vi.advanceTimersByTimeAsync(30_000);
  expect(ctx.api.analysis).toHaveBeenCalledTimes(2);

  tab.visibilityState = "visible";
  tab.dispatchEvent(new Event("visibilitychange"));
  await flush();
  expect(ctx.api.analysis).toHaveBeenCalledTimes(3);
  expect(f.overview.value).not.toBe(previous);

  scope.stop();
  tab.dispatchEvent(new Event("visibilitychange"));
  await vi.advanceTimersByTimeAsync(30_000);
  expect(ctx.api.analysis).toHaveBeenCalledTimes(3);
});

it("按得分率排序时正式零分参与排名，暂无得分率总是在后面，同分按题号", async () => {
  const current = task(), summary = analysis();
  summary.questions = [null, 100, 0, 0].map((rate, index) => ({
    ...summary.questions[0]!, paperItemId: uuid(11 + index), order: index + 1, rate,
    gradedCount: rate === null ? 0 : 1,
    average: rate === null ? null : rate / 20,
  }));
  current.questions = summary.questions.map(question => ({
    paperItemId: question.paperItemId, order: question.order, questionType: question.questionType,
    score: question.fullScore,
  }));
  current.paper = { ...current.paper, questionCount: 4, fullScore: 20 };
  summary.stats = { ...summary.stats, fullScore: 20, graded: 0, pending: 1, average: null, max: null, min: null };
  summary.distribution = summary.distribution.map(band => ({ ...band, count: 0 }));
  ctx.task.value = current;
  ctx.api.analysis.mockResolvedValue(summary);
  ctx.api.results.mockRejectedValue(unavailable());
  const f = scope.run(useAnalytics)!;
  await flush();
  expect(f.sortedQuestions.value.map(question => question.order)).toEqual([1, 2, 3, 4]);
  await f.navigate({ questionSort: "rate_asc" });
  expect(f.sortedQuestions.value.map(question => question.order)).toEqual([3, 4, 2, 1]);
  await f.navigate({ questionSort: "rate_desc" });
  expect(f.sortedQuestions.value.map(question => question.order)).toEqual([2, 3, 4, 1]);
});

it("只读核查容忍student对象键顺序差异，阅卷链接携带当前位置", async () => { ctx.route.query = { view: "matrix", answerId: uuid(61), classId: uuid(30) }; const f = scope.run(useAnalytics)!; await flush(); expect(f.answerError.value).toBe(""); expect(f.answer.value?.answerId).toBe(uuid(61)); const target = f.gradingTarget(); expect(target.query).toMatchObject({ mode: "student", reviewStatus: "all", classId: uuid(30), answerId: uuid(61), paperItemId: uuid(11) }); expect(target.query.analysisReturn).toContain(`/live/teacher/tasks/${uuid(20)}/analysis?`); expect(target.query.analysisReturn).toContain("view=matrix"); });

it("用户核验期间保留工作区并在同人核验完成后重读", async () => {
  const f = scope.run(useAnalytics)!;
  await flush();
  const overview = f.overview.value, page = f.results.value, details = f.details.value;
  ctx.session.checking = true;
  ctx.session.scopeEpoch++;
  await flush();
  expect(f.overview.value).toBe(overview);
  expect(f.results.value).toBe(page);
  expect(f.details.value).toBe(details);
  expect(ctx.api.analysis).toHaveBeenCalledTimes(1);
  expect(resultReads()).toHaveLength(2);
  ctx.session.checking = false;
  await flush();
  expect(ctx.api.analysis).toHaveBeenCalledTimes(2);
  expect(resultReads()).toHaveLength(4);
  expect(resultReads().filter(([, pageSize]: [number, number]) => pageSize === 50)).toHaveLength(2);
});

it("身份变化立即清除统计、核查和图片缓存，迟到响应不回填", async () => {
  ctx.route.query = { answerId: uuid(61) };
  const f = scope.run(useAnalytics)!;
  await flush();
  await f.loadPaper();
  expect(f.answer.value?.answerId).toBe(uuid(61));
  expect(f.paper.value?.id).toBe(uuid(10));
  let resolveOverview!: (value: unknown) => void;
  const pendingResults: (() => void)[] = [];
  ctx.api.analysis.mockImplementationOnce(() => new Promise(resolve => { resolveOverview = resolve; }));
  ctx.api.results.mockImplementation((_taskId: string, { page, pageSize }: AnalysisLocation) => new Promise(resolve => {
    pendingResults.push(() => resolve({ ...results(), page, pageSize }));
  }));
  const pending = f.load();
  await flush();
  ctx.session.workspaceEpoch++;
  ctx.session.user = null;
  expect(f.overview.value).toBeNull();
  expect(f.results.value).toBeNull();
  expect(f.details.value).toBeNull();
  expect(f.answer.value).toBeNull();
  expect(f.paper.value).toBeNull();
  resolveOverview(analysis());
  for (const resolve of pendingResults) resolve();
  await pending;
  await flush();
  expect(f.overview.value).toBeNull();
  expect(f.results.value).toBeNull();
  expect(f.details.value).toBeNull();
  expect(f.answer.value).toBeNull();
  expect(f.paper.value).toBeNull();
});

it("概览迟到时结果可先显示，换班后旧概览不能覆盖新范围", async () => {
  let resolveOverview!: (value: unknown) => void;
  ctx.api.analysis.mockImplementationOnce(() => new Promise(resolve => { resolveOverview = resolve; }));
  const f = scope.run(useAnalytics)!;
  await flush();
  expect(f.results.value?.total).toBe(2);
  expect(f.overview.value).toBeNull();
  await f.changeClass(uuid(30));
  await flush();
  expect(ctx.api.analysis).toHaveBeenCalledTimes(2);
  expect(resultReads()).toHaveLength(4);
  expect(f.overview.value?.scope.classId).toBe(uuid(30));
  expect(f.results.value?.scope.classId).toBe(uuid(30));
  resolveOverview(analysis());
  await flush();
  expect(f.overview.value?.scope.classId).toBe(uuid(30));
  expect(f.results.value?.scope.classId).toBe(uuid(30));
});

it("切班重置学生页码并关闭核查，保留题组", async () => { ctx.route.query = { view: "matrix", page: "3", questionPage: "2", answerId: uuid(61) }; ctx.api.results.mockReturnValue(new Promise(() => {})); const f = scope.run(useAnalytics)!; await f.changeClass(uuid(30)); expect(ctx.route.query).toMatchObject({ classId: uuid(30), page: "1", questionPage: "2" }); expect(ctx.route.query).not.toHaveProperty("answerId"); });
it("旧深链仍只查找原来学生页，新明细核查使用自己的批次", async () => {
  ctx.route.query = { view: "matrix", matrixDisplay: "table", page: "2", pageSize: "1", answerId: uuid(61) };
  const f = scope.run(useAnalytics)!;
  await flush();
  expect(f.results.value?.items.map(row => row.taskStudentId)).toContain(uuid(42));
  expect(f.selection.value).toBeNull();
  expect(ctx.grading.answer).not.toHaveBeenCalled();

  const row = f.details.value!.items[0]!;
  await f.openAnswer(row, row.cells[0]!, "table");
  await flush();
  expect(ctx.route.query).toMatchObject({ page: "2", pageSize: "1", detailPage: "1", matrixDisplay: "table", answerId: uuid(61) });
  expect(f.answer.value?.answerId).toBe(uuid(61));
  expect(f.gradingTarget().query.analysisReturn).toContain("detailPage=1");
});

it("改分使答案移出原排序批次时，核查返回仍须匹配班级、学生和题目", async () => {
  ctx.route.query = {
    scoreSort: "score_asc", classId: uuid(30), page: "2", pageSize: "1",
    answerId: uuid(61), taskStudentId: uuid(41), paperItemId: uuid(11),
  };
  const f = scope.run(useAnalytics)!;
  await flush();
  expect(f.selection.value).toBeNull();
  expect(f.inspectionTarget.value).toEqual({ taskStudentId: uuid(41), paperItemId: uuid(11) });
  expect(ctx.grading.answer).toHaveBeenCalledExactlyOnceWith(uuid(20), uuid(61), expect.any(AbortSignal), true);
  expect(f.answer.value?.answerId).toBe(uuid(61));

  const correct = answer();
  for (const mismatched of [
    { ...correct, student: { ...correct.student, classId: uuid(39) } },
    { ...correct, taskStudentId: uuid(42) },
    { ...correct, paperItemId: uuid(12) },
    { ...correct, answerId: uuid(62) },
  ]) {
    ctx.grading.answer.mockResolvedValueOnce(mismatched);
    await f.retryInspection();
    expect(f.answer.value).toBeNull();
    expect(f.answerError.value).not.toBe("");
  }
});

it("父任务在同一身份和同一编号刷新时保留数据", async () => {
  const f = scope.run(useAnalytics)!;
  await flush();
  const overview = f.overview.value, page = f.results.value, details = f.details.value;
  ctx.task.value = task();
  await flush();
  expect(f.overview.value).toBe(overview);
  expect(f.results.value).toBe(page);
  expect(f.details.value).toBe(details);
  expect(ctx.api.analysis).toHaveBeenCalledTimes(1);
  expect(resultReads()).toHaveLength(2);
});
