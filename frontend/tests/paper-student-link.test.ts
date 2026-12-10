import { describe, expect, it } from "vitest";
import { analysisLocation, analysisQuery } from "../src/live/analytics/location";
import { parseAnalysisReturn, readAnalysisReturn, sameAnalysisLocation, writeAnalysisReturn, type AnalysisReturnMemory } from "../src/live/analytics/return-memory";
import { nextRestoreAction, type RestoreProgress } from "../src/live/analytics/return-restore";
import { sourceTaskId, studentAnalysisTarget } from "../src/live/analytics/student-link";
import { canonicalAnalysisPath } from "../src/live/grading/analysis-return";
import { uuid } from "./grading-support";

const taskId = uuid(10);
const studentId = uuid(20);
const memory = (): AnalysisReturnMemory => ({
  taskId,
  location: { scoreSort: "score_asc", page: "1", pageSize: "20", questionPage: "1" },
  focusTaskStudentId: uuid(31),
  origin: "scores",
  scrolls: { window: 480, scores: 120, matrix: 40, questions: 90 },
  scorePages: 2,
  detailPages: 1,
  pending: true,
});
function store() {
  const items = new Map<string, string>();
  return { getItem: (key: string) => items.get(key) ?? null, setItem: (key: string, value: string) => { items.set(key, value); } };
}
const ready = (patch: Partial<RestoreProgress> = {}): RestoreProgress => ({
  scoresReady: true, scoresLoading: false, scoresHasMore: false, scoreBlocked: false, scorePagesLoaded: 2, scoreHasFocus: true,
  detailsReady: true, detailsLoading: false, detailsHasMore: false, detailBlocked: false, detailPagesLoaded: 1, detailHasFocus: true,
  targetScorePages: 2, targetDetailPages: 1, ...patch,
});

describe("试卷分析里的学生姓名", () => {
  it("带上当前排序、班级和能覆盖该卷的学生分析地址", () => {
    const target = studentAnalysisTarget({
      studentId, subject: " 科学 ", publishedAt: "2026-01-15T02:00:00Z", serverTime: "2026-11-16T16:00:00.000Z",
      taskId, taskTitle: " 期中科学卷 ", location: analysisLocation({ classId: uuid(30), scoreSort: "score_asc", detailSort: "score_desc" }),
    });
    expect(target).toMatchObject({ path: `/live/teacher/learning/students/${studentId}` });
    const query = target.query as Record<string, string>;
    expect(query.subject).toBe("科学");
    expect(query.paperTitle).toBe("期中科学卷");
    expect(query.from < "2026-02-01").toBe(true);
    expect(canonicalAnalysisPath(query.paperReturn!)).toBe(`/live/teacher/tasks/${taskId}/analysis?classId=${uuid(30)}&page=1&pageSize=20&questionPage=1&scoreSort=score_asc&detailSort=score_desc`);
    expect(sourceTaskId(query.paperReturn)).toBe(taskId);
    expect(studentAnalysisTarget({ studentId: "bad", subject: "科学", publishedAt: "2026-11-01T00:00:00Z", serverTime: "2026-11-16T16:00:00Z", taskId, taskTitle: "卷", location: analysisLocation({}) }).path).toBe("/live/teacher/learning/students");
  });
  it("返回记忆只在同一任务、同一排序下生效，用过一次就不再高亮", () => {
    const saved = store();
    const value = memory();
    writeAnalysisReturn(saved, value);
    expect(readAnalysisReturn(saved, taskId, { scoreSort: "score_asc" })?.focusTaskStudentId).toBe(uuid(31));
    expect(readAnalysisReturn(saved, taskId, { scoreSort: "score_desc" })).toBeNull();
    expect(readAnalysisReturn(saved, uuid(11), { scoreSort: "score_asc" })).toBeNull();
    expect(sameAnalysisLocation({ scoreSort: "score_asc" }, value.location)).toBe(true);
    expect(sameAnalysisLocation(analysisQuery(analysisLocation({ scoreSort: "score_asc", page: "1" })), value.location)).toBe(true);
    expect(parseAnalysisReturn({ ...value, pending: false })?.pending).toBe(false);
    expect(parseAnalysisReturn({ ...value, origin: "outside" })).toBeNull();
    expect(parseAnalysisReturn({ ...value, focusTaskStudentId: "bad" })).toBeNull();
  });
  it("先补齐被点开的学生所在页，再恢复滚动", () => {
    expect(nextRestoreAction(ready({ scoresReady: false }))).toBe("wait");
    expect(nextRestoreAction(ready({ scoreHasFocus: false, scoresHasMore: true, scorePagesLoaded: 1 }))).toBe("load-scores");
    expect(nextRestoreAction(ready({ scorePagesLoaded: 1, scoresHasMore: true }))).toBe("load-scores");
    expect(nextRestoreAction(ready({ detailsReady: false }))).toBe("wait");
    expect(nextRestoreAction(ready({ detailHasFocus: false, detailsHasMore: true, detailPagesLoaded: 1 }))).toBe("load-details");
    expect(nextRestoreAction(ready({ detailHasFocus: false, detailsHasMore: true, detailBlocked: true }))).toBe("apply");
    expect(nextRestoreAction(ready({ scoreHasFocus: false, scoresHasMore: true, scorePagesLoaded: 40 }))).toBe("apply");
    expect(nextRestoreAction(ready())).toBe("apply");
  });
});
