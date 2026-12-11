import { beforeEach, describe, expect, it } from "vitest";
import { clearLearningMemory, learningGeneration, learningIdentity, learningListTarget, rememberLearningQuery } from "../src/live/learning/memory";
import { taskFilters } from "../src/live/tasks/model";
import { uuid } from "./task-support";

const teacher = `${uuid(1)}:teacher`, other = `${uuid(2)}:teacher`;
beforeEach(clearLearningMemory);
describe("真实学情任务选择位置只保留本标签页当前教师", () => {
  it("仅保存已应用的合法任务筛选，返回地址固定且结果复制", () => {
    learningIdentity(teacher);
    rememberLearningQuery(teacher, taskFilters({ page: "3", pageSize: "50", classId: uuid(30), subject: "科学", keyword: "单元测验", answerId: uuid(55), returnTo: "https://example.com" }), learningGeneration());
    const target = learningListTarget(teacher);
    expect(target).toEqual({ path: "/live/teacher/learning/tasks", query: { page: "3", pageSize: "50", classId: uuid(30), subject: "科学", keyword: "单元测验", owner: "all" } });
    target.query.keyword = "改了副本";
    expect(learningListTarget(teacher).query.keyword).toBe("单元测验");
  });
  it("同人核验不清除；换人、退出清除，迟到旧代次不能复活记忆", () => {
    learningIdentity(teacher); const generation = learningGeneration();
    rememberLearningQuery(teacher, taskFilters({ keyword: "本人查询" }), generation);
    learningIdentity(teacher); expect(learningListTarget(teacher).query.keyword).toBe("本人查询");
    learningIdentity(other); expect(learningListTarget(teacher).query).toEqual({}); expect(learningListTarget(other).query).toEqual({});
    learningIdentity(teacher); rememberLearningQuery(teacher, taskFilters({ keyword: "迟到查询" }), generation);
    expect(learningListTarget(teacher).query).toEqual({});
    rememberLearningQuery(teacher, taskFilters({ keyword: "当前查询" }), learningGeneration());
    learningIdentity(null); expect(learningListTarget(teacher).query).toEqual({});
  });
  it("没有内存记录时返回默认列表，学生不能写入教师查询", () => {
    expect(learningListTarget(null)).toEqual({ path: "/live/teacher/learning/tasks", query: {} });
    learningIdentity(`${uuid(3)}:student`);
    rememberLearningQuery(`${uuid(3)}:student`, taskFilters({ keyword: "学生输入" }), learningGeneration());
    expect(learningListTarget(`${uuid(3)}:student`).query).toEqual({});
  });
});
