import { describe, expect, it } from "vitest";
import { ancestorIds, draftBody, draftForNode, draftMutable, managementLocation, managementQuery, mutableNode, newNodeDraft, nodeStatus, treeForNodes, validateNodeDraft } from "../src/live/knowledge/management-model";
import type { KnowledgeNode } from "../src/live/knowledge/types";
const id = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const time = "2026-11-12T00:00:00.123456Z";
const node = (n: number, kind: KnowledgeNode["nodeType"], parent: number | null, name: string, order = n): KnowledgeNode => ({ id: id(n), nodeType: kind, parentId: parent === null ? null : id(parent), name, sortOrder: order, status: "active", effectiveActive: true, selectable: kind === "point", createdAt: time, updatedAt: time, ...(kind === "point" ? { contentScope: "textbook", description: "原说明", boundary: "原边界", sourceRefs: [{ title: "教材", url: "https://example.org/book", location: "第7页" }] } : {}), ...(kind === "book" ? { subject: "科学", publisher: "教育科学出版社", edition: "2026年新编", gradeLevel: 5, volume: "上册" } : {}) });
const catalog = () => [node(1, "book", null, "五年级上册"), node(2, "unit", 1, "微小世界"), node(3, "lesson", 2, "第7课微生物与人类"), node(4, "point", 3, "食品制作"), node(5, "point", 3, "食物霉变"), node(6, "unit", 1, "运动和力"), node(7, "lesson", 6, "第1课运动"), node(8, "point", 7, "观察方法")];
describe("知识目录导航、编辑与请求边界", () => {
  it("搜索命中具体点时保留四层路径，不带入不相干分支", () => {
    const tree = treeForNodes(catalog(), "食品制作");
    expect(tree.map(n => n.id)).toEqual([id(1)]);
    expect(tree[0]!.children.map(n => n.id)).toEqual([id(2)]);
    expect(tree[0]!.children[0]!.children[0]!.children.map(n => n.id)).toEqual([id(4)]);
  });
  it("目录版本和上级可参与搜索；状态筛选保留定位路径", () => {
    const rows = catalog(); rows[2]!.status = "inactive"; rows[2]!.effectiveActive = false; rows[3]!.effectiveActive = false;
    expect(treeForNodes(rows, "2026年新编")).toHaveLength(1);
    const unavailable = treeForNodes(rows, "", "inactive");
    expect(unavailable[0]!.children[0]!.children[0]!.children.map(n => n.id)).toEqual([id(4)]);
    expect(nodeStatus(rows[2]!)).toBe("自身已停用"); expect(nodeStatus(rows[3]!)).toBe("上级已停用");
    expect(ancestorIds(id(4), rows)).toEqual([id(1), id(2), id(3), id(4)]);
  });
  it("同名不同归属独立导航，排序只依显示顺序和稳定编号", () => {
    const rows = catalog(); rows[3]!.name = rows[7]!.name; rows[5]!.sortOrder = 1;
    const tree = treeForNodes(rows, "观察方法");
    expect(tree[0]!.children.map(n => n.id)).toEqual([id(6), id(2)]);
    expect(tree[0]!.children.flatMap(n => n.children.flatMap(l => l.children)).map(n => n.id)).toEqual([id(8), id(4)]);
  });
  it("完整恢复和生成目录网址，仅保留固定字段", () => {
    const query = { nodeId: id(4), tab: "questions", keyword: "微生物", availability: "inactive", questionKeyword: "食品", questionStatus: "archived", questionPage: "3", returnTo: "https://evil.invalid" };
    const state = managementQuery(query); expect(managementQuery(managementLocation(state) as Record<string, string>)).toEqual(state);
    expect(managementLocation(state)).not.toHaveProperty("returnTo");
    expect(managementQuery({ nodeId: "不是编号", questionPage: "Infinity", tab: "bad", availability: "bad", keyword: ["x"] })).toEqual({ nodeId: "", tab: "info", keyword: "", availability: "all", questionKeyword: "", questionStatus: "all", questionPage: 1 });
  });
  it("大写UUID链接规范化后仍能匹配服务器节点并展开祖先", () => {
    const uppercase = "AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA";
    const node = { ...catalog()[3]!, id: uppercase.toLowerCase() };
    const rows = [...catalog().slice(0, 3), node];
    const parsed = managementQuery({ nodeId: uppercase });
    expect(parsed.nodeId).toBe(uppercase.toLowerCase()); expect(ancestorIds(parsed.nodeId, rows)).toHaveLength(4);
  });
  it("启停请求保留所有原说明来源和顺序，只去除只读及身份字段", () => {
    const point = catalog()[3]!;
    expect({ ...mutableNode(point), status: "inactive" }).toEqual({ name: point.name, sortOrder: point.sortOrder, status: "inactive", contentScope: "textbook", description: "原说明", boundary: "原边界", sourceRefs: [{ title: "教材", url: "https://example.org/book", location: "第7页" }] });
    const body = draftMutable(draftForNode(point));
    for (const key of ["id", "nodeType", "parentId", "subject", "createdAt", "updatedAt", "effectiveActive", "selectable"]) expect(body).not.toHaveProperty(key);
    expect(body).toEqual(mutableNode(point));
    body.sourceRefs![0]!.title = "新来源"; expect(point.sourceRefs![0]!.title).toBe("教材");
  });
  it("新册书只提交身份字段，学科和版本去首尾空白；节点名称不默改", () => {
    const draft = { ...newNodeDraft(), name: "五年级上册", subject: " 科学 ", publisher: " 教育科学出版社 ", edition: " 2026年新编 " };
    expect(draftBody(draft)).toMatchObject({ subject: "科学", publisher: "教育科学出版社", edition: "2026年新编" });
    expect(draftBody(draft)).not.toHaveProperty("contentScope");
    draft.name = "五年级 上册"; expect(validateNodeDraft(draft, [])).toContain("空白"); expect(draft.name).toBe("五年级 上册");
  });
  it("同父重名包含停用点，同名异课和保留自己名称允许", () => {
    const rows = catalog(); rows[3]!.status = "inactive";
    const draft = draftForNode(rows[3]!);
    expect(validateNodeDraft(draft, rows)).toContain("已存在");
    expect(validateNodeDraft(draft, rows, rows[3]!.id)).toBe("");
    draft.parentId = id(7); expect(validateNodeDraft(draft, rows)).toBe("");
  });
  it("具体点必填范围说明、校验来源与整数顺序，空白来源不形成写入记录", () => {
    const draft = { ...newNodeDraft("point", id(3)), name: "知识点", sourceRefs: [{ title: "", url: "", location: "" }] };
    expect(validateNodeDraft(draft, [])).toContain("考查说明");
    draft.description = "知识内容"; expect(validateNodeDraft(draft, [])).toBe(""); expect(draftBody(draft).sourceRefs).toEqual([]);
    draft.sourceRefs[0]!.title = "来源"; expect(validateNodeDraft(draft, [])).toContain("网址");
    draft.sourceRefs[0]!.url = "https://has space"; expect(validateNodeDraft(draft, [])).toContain("网址");
    draft.sourceRefs[0]!.url = "https://example.org"; expect(validateNodeDraft(draft, [])).toBe("");
    draft.sortOrder = 1.5; expect(validateNodeDraft(draft, [])).toContain("正整数");
  });
});
