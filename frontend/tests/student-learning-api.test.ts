import { beforeEach, expect, it, vi } from "vitest";
import { clearLearningMemory, learningGeneration, learningIdentity } from "../src/live/learning/memory";
import { rememberStudentQuery, studentListTarget } from "../src/live/learning/students/selection-memory";
import { filters, uuid } from "./student-learning-support";
const ctx = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../src/live/session", () => ({ useLiveSession: () => ({ authorizedRequest: ctx.request }) }));
import { useStudentLearningApi } from "../src/live/learning/students/api";
beforeEach(() => { ctx.request.mockReset(); clearLearningMemory(); });
it("A67 读取班级色块并正确编码学科与关键词", () => {
  const signal = new AbortController().signal; useStudentLearningApi().list({ keyword: "001%_ 科学", classId: uuid(30), subject: "数学", page: 2, pageSize: 50 }, signal);
  const [url, options] = ctx.request.mock.calls[0]!; expect(url).toContain("/teacher/learning/students?"); const query = new URLSearchParams(url.split("?")[1]); expect(Object.fromEntries(query)).toEqual({ keyword: "001%_ 科学", classId: uuid(30), subject: "数学", page: "2", view: "classes", pageSize: "50" }); expect(options).toEqual({ signal }); expect(options).not.toHaveProperty("body");
});
it("A68 发送学科、UTC范围和分页，启用近期成绩和失分点并保留取消信号", () => {
  const signal = new AbortController().signal;
  useStudentLearningApi().analysis(uuid(51), filters, signal);
  const [url, options] = ctx.request.mock.calls[0]!;
  expect(url).toContain(`/teacher/learning/students/${uuid(51)}?`);
  expect(Object.fromEntries(new URLSearchParams(url.split("?")[1]))).toEqual({ subject: "科学", from: filters.from, to: filters.to, page: "1", pageSize: "20", includeRecent: "true", includeRecentLossPoints: "true" });
  expect(options).toEqual({ signal });
});
it("返回列表位置仅在原教师与原学习区代次恢复，不接受学生或旧代次的迟到保存", () => {
  const owner = `${uuid(1)}:teacher`; learningIdentity(owner); const generation = learningGeneration(); rememberStudentQuery(owner, { keyword: "001", page: 2, pageSize: 50 }, generation); expect(studentListTarget(owner).query).toMatchObject({ keyword: "001", page: "2", pageSize: "50" }); expect(studentListTarget(`${uuid(2)}:teacher`).query).toEqual({});
  clearLearningMemory(); learningIdentity(owner); rememberStudentQuery(owner, { keyword: "旧请求", page: 1, pageSize: 20 }, generation); expect(studentListTarget(owner).query).toEqual({}); rememberStudentQuery(`${uuid(51)}:student`, { keyword: "学生", page: 1, pageSize: 20 }, learningGeneration()); expect(studentListTarget(`${uuid(51)}:student`).query).toEqual({});
});
it("返回位置是副本，使用者无法修改存储的已应用筛选", () => { const owner = `${uuid(1)}:teacher`; learningIdentity(owner); rememberStudentQuery(owner, { keyword: "001", page: 1, pageSize: 20 }, learningGeneration()); const returned = studentListTarget(owner); returned.query.keyword = "污染"; expect(studentListTarget(owner).query.keyword).toBe("001"); });
