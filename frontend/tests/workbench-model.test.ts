import { describe, expect, it } from "vitest";
import { assertDashboard } from "../src/live/workbench/model";
import { dashboard, dashboardTask, dashboardTime } from "./workbench-support";

describe("真实教师工作台数据契约", () => {
  it("空教师的零指标和空列表有效，不凭零指标推断没有历史任务", () => {
    expect(() => assertDashboard(dashboard({ openTasks: 0, pendingSubmissions: 0, submittedSubmissions: 0, gradedSubmissions: 0, pendingTasks: [], recentTasks: [] }))).not.toThrow();
    const closed = { ...dashboardTask(20, 0), status: "closed" as const, availability: "closed" as const, closedAt: dashboardTime };
    expect(() => assertDashboard(dashboard({ openTasks: 0, pendingSubmissions: 0, submittedSubmissions: 0, pendingTasks: [], recentTasks: [closed] }))).not.toThrow();
  });
  it("全历史总数大于截取列表有效，两个列表相同任务不会重复累计", () => {
    expect(() => assertDashboard(dashboard({ openTasks: 100, pendingSubmissions: 50, submittedSubmissions: 75, gradedSubmissions: 25 }))).not.toThrow();
    expect(() => assertDashboard(dashboard())).not.toThrow();
  });
  it("已结束但尚有待阅的任务仍有效，正式零分的已阅任务可以出现在最近列表", () => {
    const pending = { ...dashboardTask(), status: "closed" as const, availability: "closed" as const, closedAt: dashboardTime };
    const graded = dashboardTask(21, 0, 1, "2026-11-12T01:00:00Z");
    expect(() => assertDashboard(dashboard({ pendingTasks: [pending], recentTasks: [graded, pending], submittedSubmissions: 2, gradedSubmissions: 1 }))).not.toThrow();
  });
  it("待阅按最早、最近按最新排序，微秒与同发布时间的编号都参与稳定排序", () => {
    const older = dashboardTask(20, 1, 0, "2026-11-11T01:00:00.123455Z"), newer = dashboardTask(21, 1, 0, "2026-11-11T01:00:00.123456Z");
    const data = dashboard({ openTasks: 2, pendingSubmissions: 2, submittedSubmissions: 2, pendingTasks: [older, newer], recentTasks: [newer, older] });
    expect(() => assertDashboard(data)).not.toThrow();
    expect(() => assertDashboard({ ...data, pendingTasks: [newer, older] })).toThrow("工作台响应");
    expect(() => assertDashboard({ ...data, recentTasks: [older, newer] })).toThrow("工作台响应");
    newer.publishedAt = older.publishedAt;
    expect(() => assertDashboard({ ...data, recentTasks: [older, newer] })).not.toThrow();
    expect(() => assertDashboard({ ...data, pendingTasks: [newer, older] })).toThrow("工作台响应");
  });
  it("同列表重复、超出5项、待阅区没有待阅和缺少待阅列表均拒绝", () => {
    const task = dashboardTask();
    expect(() => assertDashboard(dashboard({ pendingTasks: [task, task] }))).toThrow();
    expect(() => assertDashboard(dashboard({ recentTasks: Array.from({ length: 6 }, (_, n) => dashboardTask(20 + n)) }))).toThrow();
    expect(() => assertDashboard(dashboard({ pendingTasks: [dashboardTask(20, 0)] }))).toThrow();
    expect(() => assertDashboard(dashboard({ pendingTasks: [] }))).toThrow();
    const { pendingTasks: _, ...old } = dashboard(); expect(() => assertDashboard(old)).toThrow();
  });
  it("指标必须为非负安全整数并满足待阅=已收-已阅，不能少于可见任务统计", () => {
    for (const value of [-1, .5, Number.MAX_SAFE_INTEGER + 1, "1", null]) expect(() => assertDashboard({ ...dashboard(), openTasks: value })).toThrow();
    expect(() => assertDashboard(dashboard({ pendingSubmissions: 0 }))).toThrow();
    expect(() => assertDashboard(dashboard({ openTasks: 0 }))).toThrow();
    expect(() => assertDashboard(dashboard({ submittedSubmissions: 0 }))).toThrow();
  });
  it("跨列表相同编号必须同一快照，任务状态使用统一asOf校验", () => {
    expect(() => assertDashboard(dashboard({ recentTasks: [{ ...dashboardTask(), title: "不同任务名称" }] }))).toThrow();
    const scheduled = { ...dashboardTask(), opensAt: "2026-11-14T01:00:00Z", availability: "scheduled" as const };
    expect(() => assertDashboard(dashboard({ recentTasks: [scheduled], pendingTasks: [scheduled] }))).not.toThrow();
    expect(() => assertDashboard(dashboard({ asOf: "invalid" }))).toThrow();
    expect(() => assertDashboard(dashboard({ recentTasks: [{ ...scheduled, availability: "active" }] }))).toThrow();
    expect(() => assertDashboard(dashboard({ recentTasks: [{ ...dashboardTask(), publishedAt: "2026-11-14T01:00:00Z" }] }))).toThrow();
  });
});
