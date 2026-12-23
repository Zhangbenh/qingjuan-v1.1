import { describe, expect, it } from "vitest";
import { beijingDay, dateRange, defaultRange } from "../src/live/learning/students/location";
import { leaderboardAnalysisRange, teacherLeaderboardStudentLink } from "../src/live/learning/leaderboards/student-link";

const studentId = "11111111-1111-4111-8111-111111111111";
const serverTime = "2026-12-22T16:30:00.000Z"; // 北京时间 2026-12-23 00:30
const route = { fullPath: "/live/teacher/learning/leaderboards?scope=grade&gradeLevel=5&days=30&subject=数学" };

describe("教师榜单进入学生分析的学科与日期", () => {
  it("近30/90天按北京时间含当天换算，与榜单 date_window 一致", () => {
    expect(beijingDay(serverTime)).toBe("2026-12-23");
    expect(leaderboardAnalysisRange("30", serverTime)).toEqual(dateRange("2026-11-24", "2026-12-23"));
    expect(leaderboardAnalysisRange("90", serverTime)).toEqual(dateRange("2026-09-25", "2026-12-23"));
    expect(leaderboardAnalysisRange("all", serverTime)).toBeUndefined();
  });

  it("全部学科不传 subject，具体学科带上 subject，并始终附带当前榜单 returnTo", () => {
    const allSubjects = teacherLeaderboardStudentLink(studentId, { subject: "", days: "90" }, { fullPath: "/live/teacher/learning/leaderboards?days=90" }, serverTime);
    expect(allSubjects).toMatchObject({ path: `/live/teacher/learning/students/${studentId}` });
    expect(allSubjects).toEqual(expect.objectContaining({
      query: expect.objectContaining({
        ...leaderboardAnalysisRange("90", serverTime),
        returnTo: "/live/teacher/learning/leaderboards?days=90",
      }),
    }));
    expect((allSubjects as { query: Record<string, string> }).query.subject).toBeUndefined();

    const math = teacherLeaderboardStudentLink(studentId, { subject: "数学", days: "30" }, route, serverTime);
    expect((math as { query: Record<string, string> }).query).toMatchObject({
      subject: "数学",
      ...leaderboardAnalysisRange("30", serverTime)!,
      returnTo: route.fullPath,
    });
  });

  it("全部时间不传 from/to，让学生分析使用默认近90天窗口", () => {
    const target = teacherLeaderboardStudentLink(studentId, { subject: "科学", days: "all" }, { fullPath: "/live/teacher/learning/leaderboards?days=all" }, serverTime);
    const query = (target as { query: Record<string, string> }).query;
    expect(query.from).toBeUndefined();
    expect(query.to).toBeUndefined();
    expect(query.subject).toBe("科学");
    expect(defaultRange(serverTime).from).toBeDefined();
  });
});
