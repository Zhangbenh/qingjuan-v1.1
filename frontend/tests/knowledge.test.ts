import { describe, expect, it } from "vitest";
import { displayKnowledgeTag, groupTags, groupsForPoints, nodeContext, type KnowledgeNode } from "../src/live/knowledge/types";
import { filtersFromQuery, filterQuery, newQuestion, serialize, validateQuestion } from "../src/live/questions/model";
import { draftFromPaper, itemFromQuestion, serializePaper, validatePaper } from "../src/live/papers/model";
import type { CompleteQuestionDetail as QuestionDetail } from "../src/live/questions/types";
import type { PaperDetail } from "../src/live/papers/types";
const uuid = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const time = "2026-11-11T10:00:00.000001Z";
const node = (n: number, type: KnowledgeNode["nodeType"], parent: number | null, name: string): KnowledgeNode => ({ id: uuid(n), nodeType: type, parentId: parent === null ? null : uuid(parent), name, sortOrder: n, status: "active", effectiveActive: true, selectable: type === "point", ...(type === "book" ? { subject: "科学", publisher: "教科版", edition: `版本${n}`, gradeLevel: 5, volume: "上册" } : {}) });
const catalog = [node(1, "book", null, "五年级上册"), node(2, "unit", 1, "微小世界"), node(3, "lesson", 2, "第1课研究放大镜"), node(4, "point", 3, "观察方法"), node(5, "point", 3, "凸透镜的形状特征"), node(6, "unit", 1, "运动和力"), node(7, "lesson", 6, "第1课运动"), node(8, "point", 7, "观察方法"), node(9, "book", null, "五年级上册"), node(10, "unit", 9, "微小世界"), node(11, "lesson", 10, "第1课研究放大镜"), node(12, "point", 11, "观察方法")];
const map = new Map(catalog.map((value) => [value.id, value]));
function question(): QuestionDetail { const q = newQuestion("科学"); q.content.questionType = "essay"; q.content.options = []; q.content.stem = [{ type: "text", text: "题干" }]; q.content.knowledgePointIds = [uuid(4)]; q.content.knowledgeGroups = groupsForPoints(q.content.knowledgePointIds, map); q.content.knowledgeTags = groupTags(q.content.knowledgeGroups); return { ...q, id: uuid(100), status: "active", createdBy: uuid(101), createdAt: time, updatedAt: time, allowedActions: ["read", "edit"] }; }
describe("标准知识点的身份、层次和写入边界", () => {
  it("同课多点共享祖先，跨课跨单元与同名点按编号独立保留", () => {
    const groups = groupsForPoints([uuid(4), uuid(5), uuid(8), uuid(12)], map);
    expect(groups.books).toHaveLength(2); expect(groups.units).toHaveLength(3); expect(groups.lessons).toHaveLength(3); expect(groups.points).toHaveLength(4);
    expect(groups.points.filter((value) => value.name === "观察方法")).toHaveLength(3);
    expect(groupTags(groups).filter((name) => name === "观察方法")).toHaveLength(1);
    expect(Object.values(groups).flat().every((value) => !/\s|\//u.test(value.name))).toBe(true);
    expect(nodeContext(catalog[11]!, map)).toContain("版本9"); expect(nodeContext(catalog[3]!, map)).toContain("版本1");
  });
  it("请求只保存具体点编号，服务器投影和自由名称不进入写请求", () => {
    const q = question(); const body = serialize(q);
    expect(body.content.knowledgePointIds).toEqual([uuid(4)]); expect(body.content).not.toHaveProperty("knowledgeGroups"); expect(body.content).not.toHaveProperty("knowledgeTags");
    const paper = { title: "试卷", subject: "科学", description: "", items: [itemFromQuestion(q, "one")] };
    const paperContent = { ...body.content };
    delete paperContent.explanation;
    expect(body.content.explanation).toBe("");
    expect(serializePaper(paper).items[0]!.content).toEqual(paperContent);
    expect(serializePaper(paper).items[0]).not.toHaveProperty("explanation");
  });
  it("具体点必填且1—20个，拒绝重复、未知格式与超量；显示标签数量不限制", () => {
    const q = question(); q.content.knowledgeTags = Array.from({ length: 80 }, (_, i) => `标签${i}`); expect(validateQuestion(q)).toBe("");
    for (const ids of [[], [uuid(4), uuid(4)], ["自由名称"], Array.from({ length: 21 }, (_, i) => uuid(i + 200))]) { q.content.knowledgePointIds = ids; expect(validateQuestion(q)).toContain("具体知识点"); }
  });
  it("筛选使用编号与任一或全部模式，旧自由名称不会变为保存或筛选身份", () => {
    const filters = filtersFromQuery({ knowledgeNodeIds: `${uuid(2)},${uuid(3)}`, knowledgeMatch: "all", knowledgeTag: "旧标签" });
    expect(filters.knowledgeNodeIds).toEqual([uuid(2), uuid(3)]); expect(filters.knowledgeMatch).toBe("all"); expect(filters).not.toHaveProperty("knowledgeTag"); expect(filtersFromQuery(filterQuery(filters))).toEqual(filters);
  });
  it("旧快照标签只在显示时移除全部空白，原名称与存储输入不被改写", () => {
    const original = ["五年级 上册", "第4课 测量力的大小", "摩擦\t力", "换行\n知识点", "全角　空格"];
    expect(original.map(displayKnowledgeTag)).toEqual(["五年级上册", "第4课测量力的大小", "摩擦力", "换行知识点", "全角空格"]);
    expect(original).toEqual(["五年级 上册", "第4课 测量力的大小", "摩擦\t力", "换行\n知识点", "全角　空格"]);
  });
  it("旧卷内项未重新选择时保留空编号，标准项清空选择不能保存", () => {
    const q = question(), p: PaperDetail = { id: uuid(500), title: "旧试卷", subject: "科学", description: "", status: "draft", questionCount: 1, fullScore: 5, createdAt: time, updatedAt: time, createdBy: uuid(101), allowedActions: ["read", "edit"], items: [{ paperItemId: uuid(501), sourceQuestionId: q.id, order: 1, score: 5, content: { ...q.content, knowledgePointIds: [], knowledgeGroups: { books: [], units: [], lessons: [], points: [] }, knowledgeTags: ["旧知识点"] } }] };
    const legacy = draftFromPaper(p); expect(validatePaper(legacy)).toBe(""); expect(serializePaper(legacy).items[0]!.content.knowledgePointIds).toEqual([]); expect(legacy.items[0]!.question.content.knowledgeTags).toEqual(["旧知识点"]);
    p.items[0]!.content = q.content; const standard = draftFromPaper(p); standard.items[0]!.question.content.knowledgePointIds = []; expect(validatePaper(standard)).toContain("具体知识点");
  });
});
