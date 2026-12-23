import { describe, expect, it } from "vitest";
import { analysisReturnPath } from "../src/live/grading/analysis-return";
import { uuid } from "./grading-support";

const taskId = uuid(10), path = `/live/teacher/tasks/${taskId}/analysis`;
describe("阅卷返回仅接受同任务的分析位置", () => {
  it("保留班级、学生分页、题组与核查答案，兼容旧视图参数", () => {
    const query = `answerId=${uuid(30)}&questionPage=50&pageSize=100&page=3&classId=${uuid(20)}&view=matrix`;
    expect(analysisReturnPath(taskId, { analysisReturn: `${path}?${query}` })).toBe(`${path}?view=matrix&classId=${uuid(20)}&page=3&pageSize=100&questionPage=50&answerId=${uuid(30)}`);
    expect(analysisReturnPath(taskId, { analysisReturn: `${path}?${query}&matrixDisplay=table` })).toBe(`${path}?view=matrix&matrixDisplay=table&classId=${uuid(20)}&page=3&pageSize=100&questionPage=50&answerId=${uuid(30)}`);
    expect(analysisReturnPath(taskId, { analysisReturn: `${path}?answerId=${uuid(30)}&matrixDisplay=table` })).toBe(`${path}?matrixDisplay=table&answerId=${uuid(30)}`);
    expect(analysisReturnPath(taskId, { analysisReturn: `${path}?view=overview&matrixDisplay=table&answerId=${uuid(30)}` })).toBe(`${path}?view=overview&matrixDisplay=table&answerId=${uuid(30)}`);
    expect(analysisReturnPath(taskId, { analysisReturn: path })).toBe(path);
    expect(analysisReturnPath(taskId, { analysisReturn: `${path}?returnTo=${encodeURIComponent("/live/teacher/learning/classes/" + uuid(20) + "?subject=科学")}` })).toContain("returnTo=");
  });
  it("保留明细核查所属批次和得分率学生页", () => {
    const result = analysisReturnPath(taskId, {
      analysisReturn: `${path}?detailPage=2&matrixDisplay=table&page=3&answerId=${uuid(30)}`,
    });
    const returned = new URL(result!, "https://analysis.test");
    expect(returned.pathname).toBe(path);
    expect(Object.fromEntries(returned.searchParams)).toEqual({ detailPage: "2", matrixDisplay: "table", page: "3", answerId: uuid(30) });
  });
  it("保留三个板块各自的排序", () => {
    const result = analysisReturnPath(taskId, {
      analysisReturn: `${path}?scoreSort=score_asc&detailSort=score_desc&questionSort=rate_desc`,
    });
    const returned = new URL(result!, "https://analysis.test");
    expect(returned.pathname).toBe(path);
    expect(Object.fromEntries(returned.searchParams)).toEqual({
      scoreSort: "score_asc", detailSort: "score_desc", questionSort: "rate_desc",
    });
  });
  it("只有合法排序核查链接才能保留成对的学生与题目定位", () => {
    const anchors = `&answerId=${uuid(30)}&taskStudentId=${uuid(31)}&paperItemId=${uuid(32)}`;
    expect(analysisReturnPath(taskId, { analysisReturn: `${path}?scoreSort=score_asc${anchors}` })).toContain(`taskStudentId=${uuid(31)}&paperItemId=${uuid(32)}`);
    expect(analysisReturnPath(taskId, { analysisReturn: `${path}?matrixDisplay=table&detailSort=score_desc&detailPage=2${anchors}` })).toContain(`taskStudentId=${uuid(31)}&paperItemId=${uuid(32)}`);
    expect(analysisReturnPath(taskId, { analysisReturn: `${path}?page=2${anchors}` })).toBeNull();
    expect(analysisReturnPath(taskId, { analysisReturn: `${path}?scoreSort=score_asc&answerId=${uuid(30)}&taskStudentId=${uuid(31)}` })).toBeNull();
  });
  it.each([
    "https://example.com/", "//example.com/", `${path}/other`, `${path}#outside`,
    `${path}?view=matrix&view=overview`, `${path}?score=3`, `${path}?comment=hello`,
    `${path}?returnTo=https://example.com`, `${path}?returnTo=//evil.example`, `${path}?pageSize=101`, `${path}?page=0`,
    `${path}?questionPage=51`, `${path}?page=9007199254740992`, `${path}?answerId=bad`,
    `${path}?classId=bad`, `${path}?view=unknown`, `${path}?page=1.2`,
    `${path}?view=matrix&matrixDisplay=unknown`,
    `${path}?view=matrix&matrixDisplay=table&matrixDisplay=table`,
    `${path}?detailPage=2&answerId=${uuid(30)}`, `${path}?detailPage=2&matrixDisplay=table`,
    `${path}?detailPage=0&matrixDisplay=table&answerId=${uuid(30)}`,
    `${path}?detailPage=2147483648&matrixDisplay=table&answerId=${uuid(30)}`,
    `${path}?detailPage=2&detailPage=3&matrixDisplay=table&answerId=${uuid(30)}`,
    `${path}?scoreSort=score_asc&scoreSort=score_desc`, `${path}?scoreSort=rate_asc`,
    `${path}?detailSort=paper`, `${path}?questionSort=score_asc`,
    `/live/teacher/tasks/${uuid(11)}/analysis?view=matrix`,
  ])("拒绝无效或越界返回地址 %s", value => {
    expect(analysisReturnPath(taskId, { analysisReturn: value })).toBeNull();
  });
  it("数组、非编号任务和缺省不开放回跳", () => {
    expect(analysisReturnPath(taskId, { analysisReturn: [path, path] })).toBeNull();
    expect(analysisReturnPath("invalid", { analysisReturn: path })).toBeNull();
    expect(analysisReturnPath(taskId, {})).toBeNull();
  });
});
