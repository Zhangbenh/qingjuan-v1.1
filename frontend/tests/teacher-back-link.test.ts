import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf8");

describe("教师端返回按钮统一为浅绿色描边样式", () => {
  it("共用 TeacherBackLink 使用原先 paper-return 的描边按钮样式", () => {
    const source = read("../src/live/navigation/TeacherBackLink.vue");
    expect(source).toContain("display: inline-flex");
    expect(source).toContain("padding: 8px 12px");
    expect(source).toContain("border: 1px solid #c7dfd9");
    expect(source).toContain("background: #f3faf7");
    expect(source).toContain("color: #0f766e");
    expect(source).toContain("font-weight: 600");
    expect(source).toContain(".teacher-back-link:hover { background: #e7f5f0; }");
    expect(source).toContain(".teacher-back-link:focus-visible { outline: 2px solid #0f766e; outline-offset: 2px; }");
    expect(source).toContain("<router-link");
  });

  it("教师详情页不再使用旧的纯文字 back-link / paper-return / task-back", () => {
    const pages = [
      "../src/live/learning/students/StudentAnalysisPage.vue",
      "../src/live/learning/classes/ClassAnalysisPage.vue",
      "../src/live/analytics/AnalysisPage.vue",
      "../src/live/tasks/TaskDetailPage.vue",
      "../src/live/tasks/PublishPage.vue",
      "../src/live/roster/ClassDetailPage.vue",
      "../src/live/papers/PaperEditorPage.vue",
      "../src/live/questions/QuestionEditorPage.vue",
      "../src/live/question-imports/ImportJobListPage.vue",
      "../src/live/question-imports/ImportJobPage.vue",
      "../src/live/grading/GradingPage.vue",
    ];
    for (const path of pages) {
      const source = read(path);
      expect(source).toContain("TeacherBackLink");
      expect(source).not.toContain('class="paper-return"');
      expect(source).not.toContain('class="task-back"');
      expect(source).not.toContain('class="back-link">←');
    }
  });
});
