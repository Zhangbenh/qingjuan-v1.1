import { describe, expect, it } from "vitest";
import { analysisLocation, analysisQuery, analysisRequest, beijingDay, dateRange, defaultRange, paperTitleParam, rangeCoveringPublication, rangeDays, scopeError, studentFilters } from "../src/live/learning/students/location";
import { assertStudentAnalysis, assertStudentPage, trendTasks } from "../src/live/learning/students/model";
import { answerReviewStatus, isReviewLoss } from "../src/live/learning/students/answer-review";
import { filters, knowledgeResults, learningTask, studentAnalysis, studentId, studentPage, time, uuid } from "./student-learning-support";
describe("学生分析的时间与网址契约", () => {
  it("以服务器北京时间提供含今天的90个日历日，跨UTC日正确", () => {
    const range = defaultRange("2026-11-16T16:00:00.000Z");
    expect(range).toEqual({ from: "2026-08-19T16:00:00.000Z", to: "2026-11-17T16:00:00.000Z" });
    expect(Date.parse(range.to) - Date.parse(range.from)).toBe(90 * 86400000);
    expect(beijingDay("2026-11-16T15:59:59Z")).toBe("2026-11-16");
    expect(rangeDays(range.from, range.to)).toEqual({ fromDay: "2026-08-20", toDay: "2026-11-17" });
  });
  it("界面结束日期包含当天，闰日有效，非法日历和倒序被拒绝", () => {
    expect(dateRange("2024-02-29", "2024-02-29")).toEqual({ from: "2024-02-28T16:00:00.000Z", to: "2024-02-29T16:00:00.000Z" });
    expect(() => dateRange("2026-02-29", "2026-03-01")).toThrow();
    expect(() => dateRange("2026-11-18", "2026-11-17")).toThrow();
  });
  it("缺学科不猜测，非法范围不退回默认，API范围不含只读定位参数", () => {
    const missing = analysisLocation({}, time); expect(scopeError(missing)).toContain("学科");
    const location = analysisLocation({ subject: " 科学 ", from: "invalid", to: filters.to, pageSize: "101", taskId: uuid(20), answerId: uuid(61), knowledgePage: "2" }, time);
    expect(location.subject).toBe("科学"); expect(location.from).toBe("invalid"); expect(scopeError(location)).toContain("时间");
    expect(location.pageSize).toBe(20); expect(analysisRequest(location)).not.toHaveProperty("answerId");
    expect(analysisRequest(location)).not.toHaveProperty("knowledgePage"); expect(analysisQuery(location)).toHaveProperty("taskId", uuid(20));
  });
  it("列表参数保留前导零搜索，非法班级不形成路径与额外查询", () => { expect(studentFilters({ keyword: "001", classId: "bad", page: "0", pageSize: "50" })).toEqual({ keyword: "001", page: 1, pageSize: 50 }); });
  it("单元、课时、知识点视图及各自页码进入网址，不进入A68查询范围", () => {
    expect(analysisLocation({}, time).knowledgeView).toBe("unit");
    for (const knowledgeView of ["unit", "lesson", "point"] as const) {
      const location = analysisLocation({ ...analysisQuery({ ...filters, knowledgeView, knowledgePage: 3, taskId: uuid(20), answerId: uuid(61) }) }, time);
      expect(location).toMatchObject({ ...filters, knowledgeView, knowledgePage: 3, taskId: uuid(20), answerId: uuid(61) });
      expect(analysisQuery(location)).toMatchObject({ knowledgeView, knowledgePage: "3" });
      expect(analysisRequest(location)).toEqual(filters);
    }
    for (const knowledgeView of ["book", "other", "", ["lesson", "point"]]) expect(analysisLocation({ knowledgeView }, time).knowledgeView).toBe("unit");
  });
  it("试卷来源只保留合法分析地址和标题，发布时间超出近90天时把范围扩到那一天", () => {
    const taskId = uuid(77);
    const paperReturn = `/live/teacher/tasks/${taskId}/analysis?scoreSort=score_desc&classId=${uuid(30)}`;
    const location = analysisLocation({ ...analysisQuery({ ...filters, knowledgeView: "unit", knowledgePage: 1 }), paperReturn, paperTitle: " 期中卷 " }, time);
    expect(location.paperReturn).toBe(`/live/teacher/tasks/${taskId}/analysis?classId=${uuid(30)}&scoreSort=score_desc`);
    expect(location.paperTitle).toBe("期中卷");
    expect(analysisRequest(location)).toEqual(filters);
    expect(analysisQuery(location).paperReturn).toBe(location.paperReturn);
    expect(analysisLocation({ paperReturn: "https://example.com/live/teacher/tasks/" + taskId + "/analysis", paperTitle: "卷" }, time).paperReturn).toBeUndefined();
    expect(analysisLocation({ returnTo: "/live/teacher/learning/leaderboards?days=30" }, time).returnTo).toBe("/live/teacher/learning/leaderboards?days=30");
    expect(analysisLocation({ returnTo: "https://evil.example" }, time).returnTo).toBeUndefined();
    expect(paperTitleParam("")).toBeUndefined();
    expect(paperTitleParam("题".repeat(201))).toBeUndefined();
    const widened = rangeCoveringPublication("2026-01-15T02:00:00Z", "2026-11-16T16:00:00.000Z");
    expect(beijingDay(widened.from)).toBe("2026-01-15");
    expect(rangeCoveringPublication("2026-11-01T02:00:00Z", "2026-11-16T16:00:00.000Z")).toEqual(defaultRange("2026-11-16T16:00:00.000Z"));
  });
});
describe("答卷题号状态与失分筛选", () => {
  it.each([
    { answer: { answerContent: "A", score: 5, fullScore: 5 }, status: "correct", loss: false },
    { answer: { answerContent: "B", score: 0, fullScore: 5 }, status: "wrong", loss: true },
    { answer: { answerContent: ["A"], score: 2, fullScore: 5 }, status: "partial", loss: true },
    { answer: { answerContent: ["", " "], score: 0, fullScore: 5 }, status: "unanswered", loss: true },
    { answer: { answerContent: "", score: null, fullScore: 5 }, status: "unanswered", loss: false },
    { answer: { answerContent: "答案", score: null, fullScore: 5 }, status: "pending", loss: false },
  ])("题号状态 $status", ({ answer, status, loss }) => {
    expect(answerReviewStatus(answer)).toBe(status);
    expect(isReviewLoss(answer)).toBe(loss);
  });
});
describe("学生分析只读数据边界", () => {
  it("正式零分有效，历史未知分类保留未知，评分草稿不进入接口", () => { const value = studentAnalysis(); expect(() => assertStudentAnalysis(value, studentId, filters)).not.toThrow(); expect(value.stats.averageRate).toBe(0); expect(value.items[0]!.scoreRate).toBe(0); expect(value.knowledge).toEqual([]); });
  it("整卷待阅不是零分，局部正式评分仍可参与知识点，全范围统计不由当前页推算", () => {
    const value = studentAnalysis(); value.items = [{ ...learningTask(), taskId: uuid(21), taskStudentId: uuid(42), questionCount: 2, gradedCount: 1, gradingStatus: "pending", totalScore: null, scoreRate: null }];
    value.total = value.stats.assigned = 24; value.stats.submitted = 2; value.stats.pending = 1;
    value.knowledgeCoverage = { gradedAnswers: 2, classifiedAnswers: 1, unclassifiedAnswers: 1, unclassifiedTasks: 1 };
    value.knowledge = (["book", "unit", "lesson", "point"] as const).map((nodeType, index) => ({ nodeId: uuid(70 + index), nodeType, parentId: index ? uuid(69 + index) : null, name: `冻结${index}`, sortOrder: 1, scoreSum: 2, fullScoreSum: 5, rate: 40, answerCount: 1, taskCount: 1 }));
    expect(() => assertStudentAnalysis(value, studentId, filters)).not.toThrow();
    expect(value.stats.assigned).toBe(24);
    expect(value.items[0]!.scoreRate).toBeNull();
    expect(value.recent.items[0]!.scoreRate).toBe(0);
  });
  it.each(["answerContent", "referenceAnswer", "gradingDraft"])("拒绝A68夹带私有或评分正文%s", field => { const value = studentAnalysis(); Object.assign(value.items[0]!, { [field]: "不应出现" }); expect(() => assertStudentAnalysis(value, studentId, filters)).toThrow(); });
  it("近期失分点只接收有效考点与真实失分，拒绝重复和超过十个", () => {
    const value = { ...studentAnalysis(), ...knowledgeResults(Array.from({ length: 11 }, () => 90)) };
    const losses = Array.from({ length: 11 }, (_, index) => ({ nodeId: uuid(73 + index), lossCount: 1, lostScore: 10 }));
    const first = losses[0]!;
    value.recentLossPoints = losses.slice(0, 10);
    expect(() => assertStudentAnalysis(value, studentId, filters)).not.toThrow();
    for (const change of [{ nodeId: uuid(99) }, { nodeId: uuid(72) }, { lossCount: 0 }, { lossCount: 1.5 }, { lossCount: 2 }, { lostScore: 0 }, { lostScore: 0.001 }, { lostScore: 11 }, { answerId: uuid(61) }]) {
      value.recentLossPoints = [{ ...first, ...change } as typeof first];
      expect(() => assertStudentAnalysis(value, studentId, filters)).toThrow();
    }
    value.recentLossPoints = [first, first];
    expect(() => assertStudentAnalysis(value, studentId, filters)).toThrow();
    value.recentLossPoints = [losses[1]!, first];
    expect(() => assertStudentAnalysis(value, studentId, filters)).toThrow();
    value.recentLossPoints = losses;
    expect(() => assertStudentAnalysis(value, studentId, filters)).toThrow();
  });
  it("拒绝混入其他学生、其他学科与不相符范围", () => { const value = studentAnalysis(); value.items[0]!.student.studentId = uuid(99); expect(() => assertStudentAnalysis(value, studentId, filters)).toThrow(); value.items[0] = learningTask(); value.scope.subject = "数学"; expect(() => assertStudentAnalysis(value, studentId, filters)).toThrow(); });
  it("拒绝总数关系、零分/待阅混用以及重复任务", () => { const value = studentAnalysis(); value.stats.pending = 1; expect(() => assertStudentAnalysis(value, studentId, filters)).toThrow(); value.stats.pending = 0; value.items[0]!.totalScore = null; expect(() => assertStudentAnalysis(value, studentId, filters)).toThrow(); value.items = [learningTask(), learningTask()]; value.total = value.stats.assigned = 2; expect(() => assertStudentAnalysis(value, studentId, filters)).toThrow(); });
  it("只有历史权限时不接受伪装的当前身份，拒绝账号维护字段", () => { const value = studentPage(); value.items[0]!.identitySource = "history"; expect(() => assertStudentPage(value, { keyword: "", page: 1, pageSize: 20 })).toThrow(); value.items[0]!.currentClass = null; expect(() => assertStudentPage(value, { keyword: "", page: 1, pageSize: 20 })).not.toThrow(); Object.assign(value.items[0]!, { loginName: "secret" }); expect(() => assertStudentPage(value, { keyword: "", page: 1, pageSize: 20 })).toThrow(); });
  it("知识点冻结层次缺父级、得分口径不一致时拒绝，不自行查询现行目录修复", () => { const value = studentAnalysis(); value.knowledgeCoverage = { gradedAnswers: 1, classifiedAnswers: 1, unclassifiedAnswers: 0, unclassifiedTasks: 0 }; value.knowledge = [{ nodeId: uuid(70), nodeType: "point", parentId: uuid(69), name: "旧卷知识点", sortOrder: 1, scoreSum: 0, fullScoreSum: 5, rate: 0, answerCount: 1, taskCount: 1 }]; expect(() => assertStudentAnalysis(value, studentId, filters)).toThrow(); value.knowledge[0]!.nodeType = "book"; value.knowledge[0]!.parentId = null; expect(() => assertStudentAnalysis(value, studentId, filters)).not.toThrow(); value.knowledge[0]!.rate = 50; expect(() => assertStudentAnalysis(value, studentId, filters)).toThrow(); });
  it("趋势按正序排列近期已阅，保留原列表与同时间编号顺序", () => { const [grade] = studentAnalysis().recent.items; const items = [grade!, { ...grade!, taskId: uuid(21), publishedAt: "2026-11-10T01:00:00.123456Z" }]; expect(trendTasks(items).map(item => item.taskId)).toEqual([uuid(21), uuid(20)]); expect(items[0]!.taskId).toBe(uuid(20)); expect(trendTasks([{ ...grade!, taskId: uuid(22) }, grade!]).map(item => item.taskId)).toEqual([uuid(20), uuid(22)]); });
  it("拒绝近期成绩缺失、得分或均分不一致", () => {
    const value = studentAnalysis();
    value.recent.averageRate = 60;
    expect(() => assertStudentAnalysis(value, studentId, filters)).toThrow();
    value.recent.averageRate = 0;
    value.recent.items[0]!.scoreRate = 100;
    expect(() => assertStudentAnalysis(value, studentId, filters)).toThrow();
    value.recent.items = [];
    expect(() => assertStudentAnalysis(value, studentId, filters)).toThrow();
  });
});
