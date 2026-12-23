import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { assertStudentLeaderboards, assertTeacherLeaderboards } from "../src/live/learning/leaderboards/model";

const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf8");

describe("教师与学生榜单入口", () => {
  it("教师学情导航在年级分析后增加学生榜单", () => {
    const navigation = read("../src/live/learning/LearningNavigation.vue");
    expect(navigation.indexOf("年级分析")).toBeLessThan(navigation.indexOf("学生榜单"));
    expect(navigation).toContain('key: "leaderboards"');
    expect(read("../src/app/router.ts")).toContain('path: "teacher/learning/leaderboards"');
  });

  it("学生首页嵌入班级榜单，顶栏和其他作答页不出现该入口", () => {
    const tasks = read("../src/live/student/StudentTasksPage.vue");
    const shell = read("../src/live/LiveShell.vue");
    const answer = read("../src/live/student/StudentAnswerPage.vue");
    const receipt = read("../src/live/student/StudentReceiptPage.vue");
    expect(tasks).toContain("StudentLeaderboardPanel");
    expect(tasks).toContain("minmax(280px, 300px)");
    expect(tasks).toContain("band !== 'desktop'");
    expect(shell).not.toContain("班级榜单");
    expect(answer).not.toContain("StudentLeaderboardPanel");
    expect(receipt).not.toContain("StudentLeaderboardPanel");
  });

  it("桌面同时展示两榜，窄屏用标签切换，默认各取前 5 名", () => {
    const panel = read("../src/live/student/StudentLeaderboardPanel.vue");
    const api = read("../src/live/learning/leaderboards/api.ts");
    const tasks = read("../src/live/student/StudentTasksPage.vue");
    expect(panel).toContain("student-excellence-board");
    expect(panel).toContain("student-progress-board");
    expect(panel).toContain("slice(0, 5)");
    expect(panel).toContain('v-if="compact" class="board-tabs"');
    expect(panel).toContain("showExcellence");
    expect(panel).toContain("showProgress");
    expect(panel).not.toContain("expand-toggle");
    expect(tasks).toContain(":compact=\"band !== 'desktop'\"");
    expect(api).toContain('limit: filters.limit ?? "5"');
    expect(api).toContain('limit: "10"');
  });
});

describe("学生榜单响应校验", () => {
  it("拒绝公开退步榜和同伴学号", () => {
    const teacher = {
      asOf: "2026-12-22T00:00:00Z",
      rule: "口径",
      scope: { scope: "class", classId: "11111111-1111-4111-8111-111111111111", className: "一班", gradeLevel: 5, subject: null, days: 90, limit: 10, label: "一班" },
      options: { subjects: ["科学"], classes: [], grades: [5] },
      excellence: [],
      progress: [],
      decline: [],
      lagging: [],
    };
    expect(() => assertTeacherLeaderboards(teacher)).not.toThrow();
    expect(() => assertTeacherLeaderboards({ ...teacher, lagging: undefined })).toThrow(/不完整/);
    const student = {
      asOf: "2026-12-22T00:00:00Z",
      className: "一班",
      rule: "口径",
      excellence: [],
      progress: [],
      mySummary: { avgScoreRate: null, latestScoreRate: null, delta: null, gradedCount: 0, recentScores: [], excellenceRank: null, progressRank: null, gentleReminder: null },
    };
    expect(() => assertStudentLeaderboards(student)).not.toThrow();
    expect(() => assertStudentLeaderboards({ ...student, decline: [] })).toThrow(/退步/);
    expect(() => assertStudentLeaderboards({ ...student, lagging: [] })).toThrow(/后进/);
  });
});

describe("教师后进榜展示", () => {
  it("教师页以 2×2 展示优秀、进步、退步和后进四榜", () => {
    const page = read("../src/live/learning/leaderboards/TeacherLeaderboardsPage.vue");
    expect(page).toContain('title: "优秀榜"');
    expect(page).toContain('title: "进步榜"');
    expect(page).toContain('title: "退步榜"');
    expect(page).toContain('title: "后进榜"');
    expect(page).toContain("按最近最多 3 次已阅均分从低到高");
    expect(page).toContain("优秀、进步、退步和后进情况");
    expect(page).toContain("grid-template-columns: repeat(2, minmax(0, 1fr))");
    expect(page.indexOf('key: "excellence"')).toBeLessThan(page.indexOf('key: "progress"'));
    expect(page.indexOf('key: "progress"')).toBeLessThan(page.indexOf('key: "decline"'));
    expect(page.indexOf('key: "decline"')).toBeLessThan(page.indexOf('key: "lagging"'));
    expect(page).toContain("leaderboard-${board.key}");
    expect(page).toContain("studentLink(row.studentId)");
  });

  it("筛选栏范围、班级、年级和时间范围使用 Element Plus 下拉", () => {
    const page = read("../src/live/learning/leaderboards/TeacherLeaderboardsPage.vue");
    expect(page).toContain('aria-label="榜单范围"');
    expect(page).toContain('aria-label="榜单班级"');
    expect(page).toContain('aria-label="榜单年级"');
    expect(page).toContain('aria-label="榜单时间范围"');
    expect(page).toContain("<el-select v-model=\"f.form.scope\"");
    expect(page).toContain("<el-select v-model=\"f.form.classId\"");
    expect(page).toContain("<el-select v-model=\"f.form.gradeLevel\"");
    expect(page).toContain("<el-select v-model=\"f.form.days\"");
    expect(page).not.toContain("<select");
    expect(page).toContain(".cohort-filters :deep(.el-select__wrapper) { min-height: 44px; }");
  });

  it("学生端班级榜单不出现后进榜", () => {
    const panel = read("../src/live/student/StudentLeaderboardPanel.vue");
    const types = read("../src/live/learning/leaderboards/types.ts");
    expect(panel).not.toContain("后进榜");
    expect(panel).not.toContain("lagging");
    expect(types).toContain("lagging: TeacherLeaderboardItem[]");
    expect(types).not.toMatch(/interface StudentLeaderboards \{[\s\S]*lagging/);
  });
});
