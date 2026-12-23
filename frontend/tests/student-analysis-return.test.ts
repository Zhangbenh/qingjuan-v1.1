import { describe, expect, it } from "vitest";
import { studentAnalysisReturnPath } from "../src/live/grading/student-analysis-return";
import { analysisReturnPath } from "../src/live/grading/analysis-return";
import { uuid } from "./grading-support";

const taskId = uuid(10), studentId = uuid(20), path = `/live/teacher/learning/students/${studentId}`;
const params = () => new URLSearchParams({ subject: "科学", from: "2026-08-20T16:00:00Z", to: "2026-11-18T16:00:00Z", page: "2", pageSize: "20", knowledgePage: "3", taskId, answerId: uuid(30) });
const target = () => `${path}?${params()}`;

describe("学生分析阅卷返回地址的白名单", () => {
  it("保存原学生、学科、日期、任务页和知识页及核查位置", () => {
    expect(studentAnalysisReturnPath(taskId, { studentAnalysisReturn: target() })).toBe(target());
    expect(analysisReturnPath(taskId, { analysisReturn: target() })).toBeNull();
  });
  it("按固定顺序重组，支持同一瞬间的微秒范围", () => {
    const p = params(); p.set("from", "2026-11-17T01:00:00.000001Z"); p.set("to", "2026-11-17T01:00:00.000002Z");
    expect(studentAnalysisReturnPath(taskId, { studentAnalysisReturn: `${path}?${p}` })).toBe(`${path}?${p}`);
  });
  it.each(["unit", "lesson", "point"])("阅卷返回保留%s视图、知识页和原核查位置", knowledgeView => {
    const p = params(); p.set("knowledgeView", knowledgeView);
    const value = `${path}?${p}`;
    const result = studentAnalysisReturnPath(taskId, { studentAnalysisReturn: value });
    expect(result).not.toBeNull();
    expect(Object.fromEntries(new URL(result!, "http://local").searchParams)).toEqual(Object.fromEntries(p));
  });
  it("安全保留三层表现的选中节点", () => {
    const p = params();
    p.set("knowledgeNode", uuid(40));
    const result = studentAnalysisReturnPath(taskId, { studentAnalysisReturn: path + "?" + p });
    expect(new URL(result!, "http://local").searchParams.get("knowledgeNode")).toBe(uuid(40));
  });
  it.each([
    ["page", "0"], ["pageSize", "101"], ["knowledgePage", "1.2"], ["page", "9007199254740992"],
    ["taskId", uuid(11)], ["answerId", "bad"], ["from", "yesterday"], ["subject", " 科学"],
    ["subject", ""], ["subject", "知".repeat(65)], ["to", "2026-08-20T16:00:00Z"],
    ["knowledgeView", "book"], ["knowledgeView", "other"], ["knowledgeView", ""], ["knowledgeNode", "bad"],
  ])("拒绝不匹配范围或非法位置 %s", (name, value) => {
    const p = params(); p.set(name, value);
    expect(studentAnalysisReturnPath(taskId, { studentAnalysisReturn: `${path}?${p}` })).toBeNull();
  });
  it("阅卷回链可以带回试卷分析来源，并拒绝外部或带标题空白的来源", () => {
    const paperTask = uuid(12);
    const paperReturn = `/live/teacher/tasks/${paperTask}/analysis?scoreSort=score_asc&detailSort=score_desc`;
    const p = params();
    p.set("paperTitle", "期中科学卷");
    p.set("paperReturn", `/live/teacher/tasks/${paperTask}/analysis?scoreSort=score_asc&detailSort=score_desc`);
    const result = studentAnalysisReturnPath(taskId, { studentAnalysisReturn: `${path}?${p}` });
    const returned = new URL(result!, "http://local").searchParams;
    expect(returned.get("paperTitle")).toBe("期中科学卷");
    expect(returned.get("paperReturn")).toBe(paperReturn);
    p.set("paperReturn", "https://example.com/analysis");
    expect(studentAnalysisReturnPath(taskId, { studentAnalysisReturn: `${path}?${p}` })).toBeNull();
    p.set("paperReturn", paperReturn);
    p.set("paperTitle", " 期中 ");
    expect(studentAnalysisReturnPath(taskId, { studentAnalysisReturn: `${path}?${p}` })).toBeNull();
  });
  it("拒绝外部地址、未知或重复参数、片段以及非学生详情路径", () => {
    for (const value of ["https://example.com", `//example.com${target()}`, `${target()}#other`, `${target()}&page=2`, `${target()}&score=3`, `${target()}&returnTo=outside`, `${target()}&returnTo=https://example.com`, `/live/teacher/learning/students?${params()}`, `/live/teacher/learning/classes/${studentId}?${params()}`, `/live/teacher/learning/students/invalid?${params()}`]) {
      expect(studentAnalysisReturnPath(taskId, { studentAnalysisReturn: value })).toBeNull();
    }
    expect(studentAnalysisReturnPath(taskId, { studentAnalysisReturn: [target(), target()] })).toBeNull();
    expect(studentAnalysisReturnPath("invalid", { studentAnalysisReturn: target() })).toBeNull();
  });
  it("阅卷往返保留合法 returnTo，学生分析回到阅卷后再回来不丢来源页", () => {
    const returnTo = "/live/teacher/learning/leaderboards?days=30&scope=class";
    const p = params(); p.set("returnTo", returnTo);
    const result = studentAnalysisReturnPath(taskId, { studentAnalysisReturn: `${path}?${p}` });
    expect(new URL(result!, "http://local").searchParams.get("returnTo")).toBe(returnTo);
  });
});
