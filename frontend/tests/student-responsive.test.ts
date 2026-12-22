import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { compactShellEnabled, studentShellEnabled } from "../src/live/layout/responsive";

const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf8");

describe("学生壳层与教师紧凑壳层互斥", () => {
  it("学生路由或已登录学生启用学生壳层", () => {
    expect(studentShellEnabled(null, true)).toBe(true);
    expect(studentShellEnabled("student-a:student", false)).toBe(true);
    expect(studentShellEnabled("student-a:student", true)).toBe(true);
    expect(studentShellEnabled(null, false)).toBe(false);
    expect(studentShellEnabled("teacher-a:teacher", false)).toBe(false);
  });

  it("教师、登录页和未登录访客仍只用紧凑壳层", () => {
    expect(compactShellEnabled(null, false)).toBe(true);
    expect(compactShellEnabled("teacher-a:teacher", false)).toBe(true);
    expect(compactShellEnabled("student-a:student", false)).toBe(false);
    expect(compactShellEnabled("student-a:student", true)).toBe(false);
    expect(compactShellEnabled("teacher-a:teacher", true)).toBe(false);
    expect(compactShellEnabled(null, true)).toBe(false);
  });
});

describe("学生响应式样式锁在 1023 以下", () => {
  const css = read("../src/styles/responsive.css");
  const withoutComments = css.replace(/\/\*[\s\S]*?\*\//g, "");

  it("顶层仍然只有媒体查询，且没有桌面断点", () => {
    const topLevel = withoutComments
      .replace(/@media[^{]*\{(?:[^{}]|\{[^{}]*\})*\}/g, "")
      .trim();
    expect(topLevel).toBe("");
    expect(css).not.toContain("@media (min-width: 1024px)");
  });

  it("1023 以下取消学生页最小宽度，教师紧凑规则保持原样", () => {
    expect(css).toMatch(/@media \(max-width: 1023px\)[\s\S]*?body\.qj-student\s*\{\s*min-width:\s*0;/);
    expect(css).toMatch(/body\.qj-compact\s*\{\s*min-width:\s*0;/);
    expect(withoutComments).not.toContain(".live-is-teacher");
    expect(withoutComments).not.toMatch(/body\.qj-student[^{]*qj-compact/);
  });

  it("手机弹窗贴合视口并粘住页脚，平板不超过原宽度的 92vw", () => {
    const phone = css.slice(css.lastIndexOf("@media (max-width: 767px)"));
    const tablet = css.slice(css.lastIndexOf("@media (min-width: 768px) and (max-width: 1023px)"), css.lastIndexOf("@media (max-width: 767px)"));
    expect(phone).toContain("body.qj-student .el-dialog");
    expect(phone).toContain("width: 100% !important");
    expect(phone).toContain("max-width: 100% !important");
    expect(phone).toContain("position: sticky");
    expect(phone).toContain("calc(100vw - 16px)");
    expect(phone).toContain("--student-topbar-height: 56px");
    expect(tablet).toContain("body.qj-student .el-dialog");
    expect(tablet).toContain("min(var(--el-dialog-width, 50%), 92vw)");
    expect(tablet).toContain("min(420px, 92vw)");
  });

  it("触控输入至少 16px，避免 iOS 聚焦时自动放大", () => {
    const shared = css.slice(css.indexOf("body.qj-student {\n    min-width: 0;"));
    expect(shared).toMatch(/body\.qj-student input:not\(\[type="checkbox"\]\)[\s\S]*?font-size:\s*16px;/);
  });
});

describe("学生页面的手机和平板行为", () => {
  const shell = read("../src/live/LiveShell.vue");
  const tasks = read("../src/live/student/StudentTasksPage.vue");
  const intro = read("../src/live/student/StudentIntroPage.vue");
  const answer = read("../src/live/student/StudentAnswerPage.vue");
  const input = read("../src/live/student/StudentAnswerInput.vue");
  const image = read("../src/live/questions/QuestionImage.vue");
  const receipt = read("../src/live/student/StudentReceiptPage.vue");
  const knowledge = read("../src/live/student/StudentReviewKnowledge.vue");
  const wrong = read("../src/live/student/StudentWrongAnswers.vue");
  const account = read("../src/live/AccountPage.vue");

  it("外壳在学生路由或学生身份上切换 body.qj-student", () => {
    expect(shell).toContain('document.body.classList.toggle("qj-student", on)');
    expect(shell).toContain("studentShellEnabled");
    expect(shell).toContain("--student-topbar-height: 56px");
    expect(shell).toContain("--live-content-gutter: 12px");
    expect(shell).toContain("--live-content-gutter: 20px");
  });

  it("手机任务列表是单列卡片，平板表格隐藏说明列", () => {
    expect(tasks).toContain('v-if="band === \'phone\'"');
    expect(tasks).toContain("student-task-card");
    expect(tasks).toContain("<details class=\"student-task-note\">");
    expect(tasks).toContain("student-home");
    expect(tasks).not.toContain('label="说明"');
    expect(tasks).toContain("min-height: 44px");
  });

  it("说明页在手机上单列并保证返回链接的触控高度", () => {
    expect(intro).toContain("grid-template-columns: minmax(0, 1fr)");
    expect(intro).toContain(".intro-actions");
    expect(intro).toContain("min-height: 44px");
  });

  it("手机答题卡是弹出面板，底栏只有保存状态和检查并交卷", () => {
    expect(answer).toContain("答题卡 {{ completedCount }}/{{ cards.length }}");
    expect(answer).toContain("student-answer-sheet-toggle");
    expect(answer).toContain("is-open");
    expect(answer).toContain("student-phone-submit");
    expect(answer).toContain("检查并交卷");
    expect(answer).toContain("safe-area-inset-bottom");
    expect(answer).toContain("repeat(3, minmax(0, 1fr))");
    expect(answer).toContain("188px");
    expect(answer).not.toContain("上一题");
    expect(answer).not.toContain("下一题");
    expect(input).toContain("font-size: 16px");
  });

  it("题目图片在学生手机上可以点开，并支持关闭、遮罩和 Escape", () => {
    expect(image).toContain("question-lightbox");
    expect(image).toContain("qj-student");
    expect(image).toContain("关闭");
    expect(image).toContain('@click.self="preview = false"');
    expect(image).toContain('event.key === "Escape"');
    expect(image).toContain('band.value === "phone"');
  });

  it("回执页按更短的手机顶栏滚动，考点目录可折叠，作答与参考答案会换行", () => {
    expect(receipt).toContain("--review-scroll-top: 64px");
    expect(knowledge).toContain("review-directory-toggle");
    expect(knowledge).toContain("失分考点目录");
    expect(knowledge).toContain("min-height: 44px");
    expect(wrong).toContain(".review-answers { grid-template-columns: minmax(0, 1fr); }");
    expect(wrong).toContain(".review-question-header { flex-wrap: wrap;");
  });

  it("学生账户页在手机上改为单列，并放大输入与按钮", () => {
    expect(account).toContain("descriptionColumns");
    expect(account).toContain('session.user?.role === "student" && band.value === "phone" ? 1 : 2');
    expect(account).toContain("font-size: 16px");
    expect(account).toContain("min-height: 44px");
  });
});
