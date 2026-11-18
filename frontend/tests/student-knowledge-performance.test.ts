import { describe, expect, it } from "vitest";
import { ancestorNames, performanceRows } from "../src/live/learning/students/knowledge-performance";
import type { StudentKnowledgePerformance } from "../src/live/learning/students/types";
import { uuid } from "./student-learning-support";

const node = (id: number, nodeType: StudentKnowledgePerformance["nodeType"], parent: number | null, name: string, scoreSum = 2): StudentKnowledgePerformance => ({ nodeId: uuid(id), nodeType, parentId: parent === null ? null : uuid(parent), name, sortOrder: 1, scoreSum, fullScoreSum: 5, rate: scoreSum * 20, answerCount: 1, taskCount: 1 });

describe("学生表现视图只展示冻结层次及服务器汇总", () => {
  it("分层筛选保留独立编号、零分和服务器值，不相加或按同名合并", () => {
    const first = node(71, "unit", 70, "第一单元", 0), second = node(81, "unit", 80, "第一单元", 4);
    const nodes = [node(70, "book", null, "上册"), first, node(72, "lesson", 71, "第一课"), node(73, "point", 72, "观察"), node(80, "book", null, "下册"), second];
    const before = structuredClone(nodes);
    const units = performanceRows(nodes, "unit");
    expect(units).toEqual([first, second]); expect(units[0]).toBe(first); expect(units[1]).toBe(second);
    expect(performanceRows(nodes, "lesson")).toEqual([nodes[2]]); expect(performanceRows(nodes, "point")).toEqual([nodes[3]]);
    expect(nodes).toEqual(before);
  });
  it("同名课时通过祖先路径区分，当前节点名称不在路径内", () => {
    const nodes = [node(70, "book", null, "科学上册"), node(71, "unit", 70, "物质"), node(72, "lesson", 71, "第一课"), node(73, "point", 72, "观察"), node(81, "unit", 70, "生命"), node(82, "lesson", 81, "第一课")];
    expect(ancestorNames(nodes, nodes[0]!)).toEqual([]);
    expect(ancestorNames(nodes, nodes[1]!)).toEqual(["科学上册"]);
    expect(ancestorNames(nodes, nodes[2]!)).toEqual(["科学上册", "物质"]);
    expect(ancestorNames(nodes, nodes[3]!)).toEqual(["科学上册", "物质", "第一课"]);
    expect(ancestorNames(nodes, nodes[5]!)).toEqual(["科学上册", "生命"]);
  });
  it("缺少该层次时返回空集，不拿父级或知识点重新估算", () => {
    const nodes = [node(70, "book", null, "历史册书"), node(71, "unit", 70, "历史单元")];
    expect(performanceRows(nodes, "lesson")).toEqual([]); expect(performanceRows(nodes, "point")).toEqual([]);
  });
});
