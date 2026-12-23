import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { weaknessLabels } from "../src/live/learning/cohort/knowledge";
import { defaultSchoolYear, gradeAnalysisLocation, gradeQuery, gradeRequest } from "../src/live/learning/grades/location";
import { assertGradeAnalysis } from "../src/live/learning/grades/model";
import type { GradeAnalysis } from "../src/live/learning/cohort/types";

const time = "2026-12-18T02:00:00.000Z";
const classId = "11111111-1111-4111-8111-111111111111";
const pointId = "22222222-2222-4222-8222-222222222222";

function body(average: number | null): GradeAnalysis {
  const location = gradeAnalysisLocation({ schoolYear: "2026-2027", grade: "5", subject: "科学", common: "1" }, time);
  return {
    options: { schoolYears: ["2026-2027"], gradesByYear: { "2026-2027": [5] } },
    scope: { schoolYear: "2026-2027", gradeLevel: 5, subject: "科学", from: location.from, to: location.to, commonPapersOnly: true },
    asOf: time,
    coverage: {
      summary: "当前覆盖 1 个班（501班），共 1 次已阅任务。仅对比同卷模式下，共同试卷是有数据的全部 1 个班都已完成阅卷的试卷，共 1 套。",
      classes: [{ classId, className: "501班", classNumber: 1, canViewClassAnalysis: false, activeStudentCount: 30 }],
      taskCount: 1,
      gradedTaskCount: 1,
      paperCount: 1,
      commonPaperCount: 1,
      commonPaperRule: "all-classes-with-data",
      classesWithData: 1,
      gradedSubmissionCount: 1,
      assigned: 2,
      submitted: 1,
      averageSubmissionRate: 50,
      averageScoreRate: average,
      scoreBands: Array.from({ length: 5 }, (_, index) => ({ label: String(index), lowerRate: index * 20, upperRate: (index + 1) * 20, upperInclusive: index === 4, count: 0 })),
    },
    knowledgeCoverage: { gradedAnswers: 1, classifiedAnswers: 1, unclassifiedAnswers: 0, unclassifiedTasks: 0 },
    knowledge: [{ nodeId: pointId, nodeType: "point", parentId: null, name: "微小世界", sortOrder: 1, scoreSum: 40, fullScoreSum: 100, rate: 40, answerCount: 2, taskCount: 1, studentCount: 4, weakness: "class-specific", classRates: [{ classId, className: "501班", rate: 40, answerCount: 2, studentCount: 4 }] }],
    classes: [{ classId, className: "501班", classNumber: 1, canViewClassAnalysis: false, activeStudentCount: 30, gradedTaskCount: 1, submissionRate: 50, averageScoreRate: average, highScoreRate: average === null ? null : 0, attentionCount: average !== null && average < 60 ? 1 : 0, deltaFromGrade: average === null ? null : 0, scoreBands: Array.from({ length: 5 }, (_, index) => ({ label: String(index), lowerRate: index * 20, upperRate: (index + 1) * 20, upperInclusive: index === 4, count: 0 })) }],
    tasks: [{ taskId: "44444444-4444-4444-8444-444444444444", title: "2026-2027第一学期五年级第一单元微小世界复测卷", paperId: "55555555-5555-4555-8555-555555555555", paperTitle: "复测卷", publishedAt: time, classCount: 1, gradedClassCount: 1, averageScoreRate: average, submissionRate: 50, gradedCount: 1, assignedCount: 2 }],
  };
}

describe("年级分析筛选", () => {
  it("九月前使用上一学年，默认最近90天，同卷开关写入地址", () => {
    expect(defaultSchoolYear("2026-12-18T02:00:00.000Z")).toBe("2026-2027");
    expect(defaultSchoolYear("2026-08-31T15:00:00.000Z")).toBe("2025-2026");
    const location = gradeAnalysisLocation({}, time);
    expect(location.schoolYear).toBe("2026-2027");
    expect(location.gradeLevel).toBe(0);
    expect(location.commonPapersOnly).toBe(false);
    expect(location.knowledgeView).toBe("point");
    expect(Date.parse(location.to) - Date.parse(location.from)).toBe(90 * 86400000);
    const selected = gradeAnalysisLocation({ schoolYear: "2025-2026", grade: "5", subject: "科学", common: "1" }, time);
    expect(gradeRequest(selected)).toMatchObject({ schoolYear: "2025-2026", commonPapersOnly: true });
    expect(gradeQuery(selected)).toMatchObject({ schoolYear: "2025-2026", grade: "5", common: "1" });
  });

  it("页面先看薄弱知识点，未任教班级不做成链接，窄屏不锁高度", () => {
    const source = readFileSync(new URL("../src/live/learning/grades/GradeAnalysisPage.vue", import.meta.url), "utf8");
    const markers = ["grade-weak-knowledge", "grade-classes", "grade-tasks"].map(marker => source.indexOf(marker));
    expect(markers).toEqual([...markers].sort((a, b) => a - b));
    expect(source.indexOf("v-else class=\"class-name plain\"")).toBeGreaterThan(source.indexOf("v-if=\"row.canViewClassAnalysis\""));
    expect(source).toContain(".cohort-filters > label { display: grid;");
    expect(source).toContain(".cohort-filters .archive-toggle { display: flex; flex-flow: row nowrap; align-items: center; gap: 8px;");
    expect(source).toContain(".cohort-filters .archive-toggle :deep(.el-checkbox) { display: inline-flex; flex-flow: row nowrap; align-items: center;");
    expect(source).toContain("<el-select v-model=\"f.form.schoolYear\"");
    expect(source).toContain("<el-select v-model=\"f.form.gradeLevel\"");
    expect(source).toContain('aria-label="分析学年"');
    expect(source).toContain('aria-label="分析年级"');
    expect(source).toContain("正在读取学年");
    expect(source).toContain("正在读取年级");
    expect(source).toContain("<el-checkbox v-model=\"f.form.commonPapersOnly\"");
    expect(source).toContain('aria-label="仅对比同卷任务"');
    expect(source).not.toContain("<select");
    expect(source).not.toContain('type="checkbox"');
    expect(source).toContain("minmax(min(100%, 180px), 1fr)");
    expect(source).toContain("overflow-wrap: anywhere");
    expect(source).toContain("@media (max-width: 767px)");
    expect(source).not.toContain("overflow-x: auto");
    expect(source).not.toContain("max-height:");
    expect(weaknessLabels["grade-wide"]).toBe("全年级共性薄弱");
    expect(weaknessLabels["class-specific"]).toBe("个别班偏弱");
  });
});

describe("年级分析响应校验", () => {
  it("拒绝学生明细，也拒绝把空成绩写成均分", () => {
    const location = gradeAnalysisLocation({ schoolYear: "2026-2027", grade: "5", subject: "科学", common: "1" }, time);
    const filters = { schoolYear: location.schoolYear, gradeLevel: 5, subject: "科学", from: location.from, to: location.to, commonPapersOnly: true };
    const below = body(40);
    below.classes[0]!.deltaFromGrade = -12.5;
    expect(() => assertGradeAnalysis(below, filters)).not.toThrow();
    expect(() => assertGradeAnalysis(body(40), filters)).not.toThrow();
    expect(() => assertGradeAnalysis(body(null), filters)).not.toThrow();
    const hidden = body(40);
    hidden.coverage.averageScoreRate = null;
    expect(() => assertGradeAnalysis(hidden, filters)).toThrow();
    expect(() => assertGradeAnalysis({ ...body(40), classes: [{ ...body(40).classes[0], studentId: classId }] }, filters)).toThrow();
  });
});
