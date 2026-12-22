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
    };
    expect(() => assertTeacherLeaderboards(teacher)).not.toThrow();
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
  });
});
