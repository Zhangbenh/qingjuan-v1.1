import { expect, it } from "vitest";
import { assertAnalysis, assertResults, cellLabel, stemSummary } from "../src/live/analytics/model";
import { analysisLocation, analysisQuery } from "../src/live/analytics/location";
import { analysis, results, task, uuid } from "./analytics-support";
it("分析位置仅接受已约定的工作参数，保留100行和第50题组", () => { const parsed = analysisLocation({ view: "matrix", page: "2", pageSize: "100", questionPage: "50", classId: uuid(30), answerId: uuid(61), score: "5", returnTo: "https://bad.example" }); expect(parsed).toEqual({ view: "matrix", page: 2, pageSize: 100, questionPage: 50, classId: uuid(30), answerId: uuid(61) }); expect(analysisQuery(parsed)).not.toHaveProperty("score"); expect(analysisLocation({ page: "2147483648", pageSize: "101", questionPage: "51" })).toMatchObject({ page: 1, pageSize: 20, questionPage: 1 }); });
it("统一分析位置无需视图参数，保留明细核查来源与工作位置", () => {
  const parsed = analysisLocation({ view: "unknown", matrixDisplay: "table", page: "2", questionPage: "3", answerId: uuid(61) });
  expect(analysisQuery(parsed)).toEqual({ matrixDisplay: "table", page: "2", pageSize: "20", questionPage: "3", answerId: uuid(61) });
  expect(analysisQuery(analysisLocation({ view: "overview", matrixDisplay: "table" }))).toMatchObject({ view: "overview", matrixDisplay: "table" });
});
it("仅保存三个板块各自支持的排序参数", () => {
  const sorted = analysisQuery(analysisLocation({ scoreSort: "score_asc", detailSort: "score_desc", questionSort: "rate_desc" }));
  expect(sorted).toMatchObject({ scoreSort: "score_asc", detailSort: "score_desc", questionSort: "rate_desc" });
  const unsupported = analysisQuery(analysisLocation({ scoreSort: "rate_asc", detailSort: ["number", "score_asc"], questionSort: "score_desc" }));
  expect(unsupported).not.toHaveProperty("scoreSort");
  expect(unsupported).not.toHaveProperty("detailSort");
  expect(unsupported).not.toHaveProperty("questionSort");
});
it("接受正式零分及未提交，二者不混淆", () => { expect(() => assertAnalysis(analysis(), task(), analysisLocation({}))).not.toThrow(); expect(() => assertResults(results(), task(), analysisLocation({ view: "matrix" }))).not.toThrow(); expect(cellLabel(results().items[0]!.cells[0]!)).toBe("未作答·0分"); expect(cellLabel(results().items[1]!.cells[0]!)).toBe("尚未提交"); });
it("待阅分与未作答独立，不能当零分", () => { const page = results(), row = page.items[0]!; row.gradingStatus = "pending"; row.totalScore = null; row.cells[0]!.score = null; row.cells[0]!.gradingState = "pending"; expect(() => assertResults(page, task(), analysisLocation({ view: "matrix" }))).not.toThrow(); expect(cellLabel(row.cells[0]!)).toBe("未作答·待阅"); });
it("无人完整已阅时允许单题已经正式评分，整卷指标为空", () => { const a = analysis(); a.stats.graded = 0; a.stats.pending = 1; a.stats.average = a.stats.max = a.stats.min = null; a.distribution.forEach(b => b.count = 0); expect(() => assertAnalysis(a, task(), analysisLocation({}))).not.toThrow(); });
it.each(["scope", "count", "average", "distribution", "question", "extra"])("拒绝范围、口径或完整字段不符：%s", kind => { const a = analysis(); if (kind === "scope") a.scope.classId = uuid(39); if (kind === "count") a.stats.pending = 1; if (kind === "average") a.stats.average = 5.01; if (kind === "distribution") a.distribution[4]!.count = 1; if (kind === "question") a.questions[0]!.paperItemId = uuid(99); if (kind === "extra") Object.assign(a, { answers: [] }); expect(() => assertAnalysis(a, task(), analysisLocation({}))).toThrow(); });
it("接受历史题干的空文字块、大段文字与纯图摘要", () => { const a = analysis(); a.questions[0]!.stem = [{ type: "text", text: "" }, { type: "text", text: "字".repeat(50000) }]; expect(() => assertAnalysis(a, task(), analysisLocation({}))).not.toThrow(); expect(stemSummary([{ type: "image", mediaId: uuid(90) }])).toBe("图片题干"); });
it("判断选项含正确错误零频统计；主观题不伪造客观满分率", () => { const a = analysis(), t = task(); a.questions[0]!.questionType = "judge"; t.questions[0]!.questionType = "judge"; a.questions[0]!.correctRate = 0; a.questions[0]!.optionCounts = { true: 0, false: 1 }; expect(() => assertAnalysis(a, t, analysisLocation({}))).not.toThrow(); a.questions[0]!.correctRate = null; expect(() => assertAnalysis(a, t, analysisLocation({}))).toThrow(); });
it.each(["draftId", "total", "class", "header", "cells", "duplicate"])("矩阵拒绝不安全或不完整返回：%s", kind => { const p = results(); if (kind === "draftId") p.items[1]!.cells[0]!.answerId = uuid(80); if (kind === "total") p.items[0]!.totalScore = 1; if (kind === "class") p.items[0]!.student.classId = uuid(39); if (kind === "header") p.questions[0]!.fullScore = 8; if (kind === "cells") p.items[0]!.cells = []; if (kind === "duplicate") p.items[1]!.taskStudentId = p.items[0]!.taskStudentId; expect(() => assertResults(p, task(), analysisLocation({ view: "matrix" }))).toThrow(); });
