import { describe, expect, it } from "vitest";
import { canAddKnowledgeNode, canChangeKnowledgeSelection, sameKnowledgeSelection } from "../src/live/knowledge/picker-model";
import { groupsForPoints, orderedKnowledgeGroups, orderedKnowledgeIds, type KnowledgeNode } from "../src/live/knowledge/types";

const id = (value: number) => `00000000-0000-4000-8000-${String(value).padStart(12, "0")}`;
function node(value: number, nodeType: KnowledgeNode["nodeType"], parent: number | null, sortOrder: number, name: string): KnowledgeNode {
  return { id: id(value), nodeType, parentId: parent === null ? null : id(parent), sortOrder, name, status: "active", effectiveActive: true, selectable: nodeType === "point", ...(nodeType === "book" ? { subject: "科学" } : {}) };
}
// IDs and local ranks deliberately disagree with the curriculum's full path order.
const catalog = [
  node(90, "book", null, 1, "五年级上册"), node(80, "unit", 90, 1, "光"), node(70, "lesson", 80, 1, "第1课有关光的思考"),
  node(63, "point", 70, 1, "光源"), node(61, "point", 70, 2, "发光与反光"),
  node(50, "lesson", 80, 2, "第2课光是怎样传播的"), node(40, "point", 50, 1, "光沿直线传播"),
  node(30, "unit", 90, 2, "地球表面的变化"), node(20, "lesson", 30, 1, "第1课地球的表面"), node(10, "point", 20, 1, "地形"),
  node(9, "book", null, 2, "六年级上册"), node(8, "unit", 9, 1, "微小世界"), node(7, "lesson", 8, 1, "第1课放大镜"), node(6, "point", 7, 1, "观察方法"),
];
const map = new Map(catalog.map((value) => [value.id, value]));
const rules = { filterMode: false, subject: "科学", availableIds: new Set(map.keys()) };

describe("知识点选择器的目录顺序与快照边界", () => {
  it("按册书、单元、课时、具体点逐级比较，局部排序号和UUID不能混排", () => {
    const input = [id(6), id(10), id(40), id(61), id(63)];
    expect(orderedKnowledgeIds(input, map)).toEqual([id(63), id(61), id(40), id(10), id(6)]);
    expect(input).toEqual([id(6), id(10), id(40), id(61), id(63)]);
    const groups = groupsForPoints(input, map);
    expect(groups.books.map((value) => value.id)).toEqual([id(90), id(9)]);
    expect(groups.units.map((value) => value.id)).toEqual([id(80), id(30), id(8)]);
    expect(groups.lessons.map((value) => value.id)).toEqual([id(70), id(50), id(20), id(7)]);
    expect(groups.points.map((value) => value.id)).toEqual([id(63), id(61), id(40), id(10), id(6)]);
  });
  it("同父同排序号按稳定编号决定次序，同名点仍独立，未知编号可见且不会被丢弃", () => {
    const tied = new Map(map); tied.set(id(64), { ...map.get(id(63))!, id: id(64), name: "光源" });
    expect(orderedKnowledgeIds([id(999), id(64), id(63)], tied)).toEqual([id(63), id(64), id(999)]);
  });
  it("历史分组按自身祖先和排序显示；当前目录更名改序不改快照和原数组", () => {
    const frozen = groupsForPoints([id(40), id(61), id(63)], map);
    frozen.points.reverse();
    const original = structuredClone(frozen);
    const changedCatalog = new Map(map);
    changedCatalog.set(id(63), { ...map.get(id(63))!, name: "目录新名称", sortOrder: 99 });
    changedCatalog.set(id(50), { ...map.get(id(50))!, sortOrder: 0 });
    const visible = orderedKnowledgeGroups(frozen);
    expect(visible.points.map((value) => value.name)).toEqual(["光源", "发光与反光", "光沿直线传播"]);
    expect(frozen).toEqual(original); expect(visible).not.toBe(frozen); expect(visible.points).not.toBe(frozen.points);
    expect(orderedKnowledgeIds([id(40), id(61), id(63)], changedCatalog)).toEqual([id(40), id(61), id(63)]);
  });
});

describe("知识点选择器的成员变更边界", () => {
  it("勾选顺序、搜索隐藏与目录重排不构成成员变化；跨课选择保留原成员", () => {
    expect(sameKnowledgeSelection([id(63), id(40)], [id(40), id(63)])).toBe(true);
    expect(sameKnowledgeSelection([id(63), id(40)], [id(40)])).toBe(false);
    expect(canChangeKnowledgeSelection([id(63)], [id(63), id(40), id(10)], map, rules)).toBe(true);
  });
  it("编辑只新增第四层；筛选上层独立选择不隐式增加后代", () => {
    expect(canAddKnowledgeNode(id(80), map, rules)).toBe(false);
    expect(canAddKnowledgeNode(id(63), map, rules)).toBe(true);
    expect(canChangeKnowledgeSelection([], [id(80), id(40)], map, { ...rules, filterMode: true })).toBe(true);
    expect(sameKnowledgeSelection([id(80)], [id(80), id(63)])).toBe(false);
  });
  it("祖先停用禁止新增；原停用关联与未知关联允许保留或删除，移除后不能重选", () => {
    const inactive = new Map(map); inactive.set(id(80), { ...map.get(id(80))!, status: "inactive", effectiveActive: false });
    expect(canAddKnowledgeNode(id(63), inactive, rules)).toBe(false);
    expect(canChangeKnowledgeSelection([id(63), id(999)], [id(63), id(999), id(10)], inactive, rules)).toBe(true);
    expect(canChangeKnowledgeSelection([id(63), id(999)], [], inactive, rules)).toBe(true);
    expect(canChangeKnowledgeSelection([], [id(63)], inactive, rules)).toBe(false);
    expect(canChangeKnowledgeSelection([], [id(999)], inactive, rules)).toBe(false);
  });
  it("只用当前目录授权新增，目录加载失败或仅有旧快照不能授权重选", () => {
    const unavailable = { ...rules, availableIds: new Set<string>() };
    expect(canAddKnowledgeNode(id(63), map, unavailable)).toBe(false);
    expect(canChangeKnowledgeSelection([id(63)], [id(63)], map, unavailable)).toBe(true);
    expect(canChangeKnowledgeSelection([id(63)], [], map, unavailable)).toBe(true);
    expect(canAddKnowledgeNode(id(63), map, { ...rules, subject: "数学" })).toBe(false);
  });
  it("最多20个成员，达到上限仍可删除与保留，不接受第21个或未知新增", () => {
    const original = Array.from({ length: 20 }, (_, index) => id(index + 200));
    expect(canChangeKnowledgeSelection(original, [...original, id(63)], map, rules)).toBe(false);
    expect(canChangeKnowledgeSelection(original, original.slice(1), map, rules)).toBe(true);
    expect(canChangeKnowledgeSelection(original, [...original.slice(1), id(63)], map, rules)).toBe(true);
  });
});
