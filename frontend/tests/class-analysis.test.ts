import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { flagLabels, sortStudents, weakRows } from "../src/live/learning/cohort/knowledge";
import { classAnalysisLocation, classQuery, classRequest, scopeError } from "../src/live/learning/classes/location";
import { assertClassAnalysis } from "../src/live/learning/classes/model";
import type { ClassAnalysis, ClassStudent, CohortKnowledgeNode } from "../src/live/learning/cohort/types";

const time = "2026-12-18T02:00:00.000Z";
const classId = "11111111-1111-4111-8111-111111111111";
const pointId = "22222222-2222-4222-8222-222222222222";

function node(id: string, type: CohortKnowledgeNode["nodeType"], rate: number, parentId: string | null = null): CohortKnowledgeNode {
  return { nodeId: id, nodeType: type, parentId, name: type + rate, sortOrder: 1, scoreSum: rate, fullScoreSum: 100, rate, answerCount: 2, taskCount: 1, studentCount: 1 };
}

function student(name: string, rate: number | null, missing = 0, delta: number | null = null): ClassStudent {
  return { studentId: classId, name, number: name, averageScoreRate: rate, gradedTaskCount: rate === null ? 0 : 1, assignedCount: 2, submittedCount: 2 - missing, pendingCount: 0, unsubmittedCount: missing, delta, flags: [] };
}

describe("班级分析筛选与排序", () => {
  it("默认最近90个北京时间自然日，知识点视图默认从具体考点看起", () => {
    const location = classAnalysisLocation(classId, {}, time);
    expect(location.subject).toBe("");
    expect(location.knowledgeView).toBe("point");
    expect(Date.parse(location.to) - Date.parse(location.from)).toBe(90 * 86400000);
    expect(scopeError({ ...location, subject: "科学" })).toBe("");
    expect(classRequest({ ...location, subject: "科学", pointId })).toEqual({ subject: "科学", from: location.from, to: location.to, pointId });
    expect(classQuery({ ...location, subject: "科学", includeArchived: true })).toMatchObject({ archived: "1", knowledgeView: "point" });
    expect(classAnalysisLocation(classId, { returnTo: "/live/teacher/learning/grades?grade=5" }, time).returnTo).toBe("/live/teacher/learning/grades?grade=5");
    expect(classQuery({ ...location, subject: "科学", returnTo: "/live/teacher/learning/grades?grade=5" }).returnTo).toBe("/live/teacher/learning/grades?grade=5");
  });

  it("单元课时知识点按得分率从低到高，未归类不混进列表", () => {
    const rows = weakRows([node("b", "point", 80), node("a", "point", 20), node("u", "unit", 10)], "point");
    expect(rows.map(row => row.nodeId)).toEqual(["a", "b"]);
    expect(weakRows([node("u", "unit", 30), node("v", "unit", 10)], "unit").map(row => row.rate)).toEqual([10, 30]);
  });

  it("学生按均分、缺交和变化排序，没有成绩的人不被当成0分", () => {
    const rows = [student("甲", null, 3), student("乙", 90, 0, 5), student("丙", 40, 1, -20)];
    expect(sortStudents(rows, "rate").map(row => row.name)).toEqual(["丙", "乙", "甲"]);
    expect(sortStudents(rows, "missing")[0]?.name).toBe("甲");
    expect(sortStudents(rows, "delta")[0]?.name).toBe("丙");
    expect(flagLabels.attention).toBe("需关注");
  });

  it("页面顺序和窄屏规则不把表格锁在固定高度里", () => {
    const source = readFileSync(new URL("../src/live/learning/classes/ClassAnalysisPage.vue", import.meta.url), "utf8");
    const markers = ["class-weak-knowledge", "class-trend", "class-students", "class-tasks"].map(marker => source.indexOf(marker));
    expect(markers.every(index => index >= 0)).toBe(true);
    expect(markers).toEqual([...markers].sort((a, b) => a - b));
    expect(source).toContain("minmax(min(100%, 180px), 1fr)");
    expect(source).toContain("overflow-wrap: anywhere");
    expect(source).toContain("@media (max-width: 767px)");
    expect(source).not.toContain("overflow-x: auto");
    expect(source).not.toContain("max-height:");
  });

  it("筛选栏班级和归档开关使用 Element Plus，并与其他控件同一行对齐", () => {
    const source = readFileSync(new URL("../src/live/learning/classes/ClassAnalysisPage.vue", import.meta.url), "utf8");
    expect(source).toContain('aria-label="分析班级"');
    expect(source).toContain("<el-select :model-value=\"f.location.value.classId\"");
    expect(source).toContain("@change=\"onClassChange\"");
    expect(source).toContain("正在读取班级");
    expect(source).toContain("（已归档）");
    expect(source).toContain("当前班级");
    expect(source).toContain("<el-checkbox v-model=\"f.form.includeArchived\"");
    expect(source).toContain('aria-label="包含已归档班级"');
    expect(source).toContain(".cohort-filters > label { display: grid;");
    expect(source).toContain(".cohort-filters .archive-toggle { display: flex; flex-flow: row nowrap; align-items: center;");
    expect(source).toContain(".cohort-filters .archive-toggle :deep(.el-checkbox) { display: inline-flex; flex-flow: row nowrap; align-items: center;");
    expect(source).not.toContain("<select");
    expect(source).not.toContain('type="checkbox"');
  });
});

describe("班级分析响应校验", () => {
  it("拒绝把待阅学生算进均分", () => {
    const location = classAnalysisLocation(classId, { subject: "科学" }, time);
    const body: ClassAnalysis = {
      classroom: { classId, name: "501班", schoolYear: "2026-2027", gradeLevel: 5, classNumber: 1, status: "active", studentCount: 2 },
      scope: { classId, subject: "科学", from: location.from, to: location.to },
      asOf: time,
      coverage: { taskCount: 1, assigned: 2, submitted: 2, pending: 1, graded: 1, averageSubmissionRate: 100, averageScoreRate: 80, scoreBands: Array.from({ length: 5 }, (_, index) => ({ label: String(index), lowerRate: index * 20, upperRate: (index + 1) * 20, upperInclusive: index === 4, count: index === 4 ? 1 : 0 })), ungradedStudentCount: 1 },
      knowledgeCoverage: { gradedAnswers: 1, classifiedAnswers: 1, unclassifiedAnswers: 0, unclassifiedTasks: 0 },
      knowledge: [],
      knowledgeDetail: null,
      students: [{ ...student("甲", 80), studentId: classId }, { ...student("乙", null), studentId: "33333333-3333-4333-8333-333333333333", gradedTaskCount: 0 }],
      tasks: [{ taskId: "44444444-4444-4444-8444-444444444444", title: "2026-2027第一学期五年级第一单元微小世界复测卷", paperId: "55555555-5555-4555-8555-555555555555", paperTitle: "复测卷", publishedAt: time, averageScoreRate: 80, submissionRate: 100, gradedCount: 1, submittedCount: 2, assignedCount: 2 }],
    };
    expect(() => assertClassAnalysis(body, classId, { subject: "科学", from: location.from, to: location.to })).not.toThrow();
    expect(() => assertClassAnalysis({ ...body, coverage: { ...body.coverage, averageScoreRate: null } }, classId, { subject: "科学", from: location.from, to: location.to })).toThrow();
  });
});
