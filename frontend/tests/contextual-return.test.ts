import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf8");

describe("教师详情页上下文回跳且不重复默认返回", () => {
  it("学生个人分析优先试卷返回，其次 returnTo，缺省才显示返回学生选择", () => {
    const page = read("../src/live/learning/students/StudentAnalysisPage.vue");
    expect(page).toContain('v-if="f.paperReturn.value"');
    expect(page).toContain('v-else-if="f.contextualReturn.value && f.location.value.returnTo"');
    expect(page).toContain('v-if="!f.paperReturn.value && !f.location.value.returnTo"');
    expect(page).toContain("← 返回学生选择");
    expect(page).toContain("return-contextual");
    expect(page).toContain("TeacherBackLink");
  });

  it("试卷分析、任务详情和发布页使用上下文回跳文案", () => {
    expect(read("../src/live/analytics/AnalysisPage.vue")).toContain("analysisBack.label");
    expect(read("../src/live/analytics/AnalysisPage.vue")).toContain("TeacherBackLink");
    expect(read("../src/live/analytics/AnalysisPage.vue")).not.toContain("← 返回任务选择</router-link>");
    const detail = read("../src/live/tasks/TaskDetailPage.vue");
    expect(detail).toContain("contextualReturn.label");
    expect(detail).toContain("showTaskBack");
    expect(detail).toContain("hasAnalysisReturn");
    expect(detail).toContain("hasStudentAnalysisReturn");
    expect(detail).toContain("TeacherBackLink");
    expect(read("../src/live/tasks/PublishPage.vue")).toContain("publishBack.label");
    expect(read("../src/live/tasks/PublishPage.vue")).toContain("TeacherBackLink");
  });

  it("年级分析进入班级分析、班级列表和导入批次都会带上 returnTo", () => {
    expect(read("../src/live/learning/grades/GradeAnalysisPage.vue")).toContain("withReturnTo");
    expect(read("../src/live/learning/classes/ClassAnalysisPage.vue")).toContain("← 返回年级分析");
    expect(read("../src/live/learning/classes/ClassAnalysisPage.vue")).toContain("contextualReturn");
    expect(read("../src/live/learning/classes/ClassAnalysisPage.vue")).toContain("TeacherBackLink");
    expect(read("../src/live/ClassesPage.vue")).toContain("withReturnTo(`/live/teacher/classes/${row.id}`, route)");
    expect(read("../src/live/roster/ClassDetailPage.vue")).toContain("classBack.label");
    expect(read("../src/live/roster/ClassDetailPage.vue")).toContain("TeacherBackLink");
    expect(read("../src/live/question-imports/ImportJobListPage.vue")).toContain("jobLink");
    expect(read("../src/live/question-imports/ImportJobPage.vue")).toContain("importBack.label");
    expect(read("../src/live/question-imports/ImportJobPage.vue")).toContain("TeacherBackLink");
  });
});
