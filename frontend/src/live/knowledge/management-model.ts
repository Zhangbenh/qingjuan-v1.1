import type { LocationQuery, LocationQueryRaw } from "vue-router";
import { validKnowledgeId, type KnowledgeCreate, type KnowledgeNode, type KnowledgeNodeType, type KnowledgeScope, type KnowledgeWrite } from "./types";
import { DEFAULT_SUBJECT, subjectWriteError } from "../subjects";

export const nodeLabels: Record<KnowledgeNodeType, string> = { book: "册书", unit: "单元", lesson: "课时", point: "具体知识点" };
export const scopeLabels: Record<KnowledgeScope, string> = { textbook: "教材内容", textbook_extension: "教材拓展", project_extension: "项目补充" };
export interface ManagementQuery {
  nodeId: string; tab: "info" | "questions"; keyword: string; availability: "all" | "active" | "inactive";
  questionKeyword: string; questionStatus: "all" | "draft" | "active" | "archived"; questionPage: number;
}
const text = (value: unknown, max = 100) => typeof value === "string" ? Array.from(value).slice(0, max).join("") : "";
export function managementQuery(query: LocationQuery): ManagementQuery {
  const page = typeof query.questionPage === "string" && /^[1-9][0-9]*$/.test(query.questionPage) ? Number(query.questionPage) : 1;
  return { nodeId: validKnowledgeId(query.nodeId) ? query.nodeId.toLowerCase() : "", tab: query.tab === "questions" ? "questions" : "info", keyword: text(query.keyword),
    availability: query.availability === "active" || query.availability === "inactive" ? query.availability : "all",
    questionKeyword: text(query.questionKeyword), questionStatus: query.questionStatus === "draft" || query.questionStatus === "active" || query.questionStatus === "archived" ? query.questionStatus : "all",
    questionPage: Number.isSafeInteger(page) && page <= 2_147_483_647 ? page : 1 };
}
export function managementLocation(state: ManagementQuery): LocationQueryRaw {
  return { ...(state.nodeId ? { nodeId: state.nodeId } : {}), ...(state.tab === "questions" ? { tab: state.tab } : {}),
    ...(state.keyword ? { keyword: state.keyword } : {}), ...(state.availability !== "all" ? { availability: state.availability } : {}),
    ...(state.questionKeyword ? { questionKeyword: state.questionKeyword } : {}), ...(state.questionStatus !== "all" ? { questionStatus: state.questionStatus } : {}),
    ...(state.questionPage !== 1 ? { questionPage: String(state.questionPage) } : {}) };
}
export interface KnowledgeTreeNode extends KnowledgeNode { children: KnowledgeTreeNode[] }
export function sortedNodes(nodes: KnowledgeNode[]) { return [...nodes].sort((a, b) => a.sortOrder - b.sortOrder || a.id.localeCompare(b.id)); }
export function treeForNodes(nodes: KnowledgeNode[], keyword = "", availability: ManagementQuery["availability"] = "all"): KnowledgeTreeNode[] {
  const map = new Map(nodes.map((node) => [node.id, node]));
  const include = new Set<string>();
  for (const node of nodes) {
    const path: KnowledgeNode[] = []; let current: KnowledgeNode | undefined = node;
    while (current && path.length < 4) { path.unshift(current); current = current.parentId ? map.get(current.parentId) : undefined; }
    const matches = !keyword || path.map((part) => `${part.name} ${part.edition ?? ""} ${part.publisher ?? ""}`).join(" ").toLocaleLowerCase().includes(keyword.toLocaleLowerCase());
    if (!matches || availability !== "all" && node.effectiveActive !== (availability === "active")) continue;
    path.forEach((part) => include.add(part.id));
  }
  const tree = new Map<string, KnowledgeTreeNode>(sortedNodes(nodes).filter((node) => include.has(node.id)).map((node) => [node.id, { ...node, children: [] }]));
  const roots: KnowledgeTreeNode[] = [];
  tree.forEach((node) => { const parent = node.parentId ? tree.get(node.parentId) : undefined; if (parent) parent.children.push(node); else roots.push(node); });
  return roots;
}
export function ancestorIds(id: string, nodes: KnowledgeNode[]) {
  const map = new Map(nodes.map((node) => [node.id, node])); const ids: string[] = []; let current = map.get(id);
  while (current && ids.length < 4) { ids.unshift(current.id); current = current.parentId ? map.get(current.parentId) : undefined; }
  return ids;
}
export function nodeStatus(node: KnowledgeNode) { return node.status === "inactive" ? "自身已停用" : node.effectiveActive ? "已启用" : "上级已停用"; }
export function mutableNode(node: KnowledgeNode): KnowledgeWrite {
  return { name: node.name, sortOrder: node.sortOrder, status: node.status,
    ...(node.nodeType === "point" ? { contentScope: node.contentScope ?? "textbook", description: node.description ?? "", boundary: node.boundary ?? "", sourceRefs: (node.sourceRefs ?? []).map((source) => ({ title: source.title, url: source.url, location: source.location })) } : {}) };
}
export interface NodeDraft {
  nodeType: KnowledgeNodeType; parentId: string | null; name: string; sortOrder: number; status: "active" | "inactive";
  subject: string; publisher: string; edition: string; gradeLevel: number; volume: "上册" | "下册" | "全一册";
  contentScope: KnowledgeScope; description: string; boundary: string; sourceRefs: { title: string; url: string; location: string }[];
}
export function newNodeDraft(nodeType: KnowledgeNodeType = "book", parentId: string | null = null, sortOrder = 1): NodeDraft {
  return { nodeType, parentId, name: "", sortOrder, status: "active", subject: nodeType === "book" ? DEFAULT_SUBJECT : "", publisher: "", edition: "", gradeLevel: 5, volume: "上册", contentScope: "textbook", description: "", boundary: "", sourceRefs: [] };
}
export function draftForNode(node: KnowledgeNode): NodeDraft {
  return { ...newNodeDraft(node.nodeType, node.parentId, node.sortOrder), ...mutableNode(node), subject: node.subject ?? "", publisher: node.publisher ?? "", edition: node.edition ?? "", gradeLevel: node.gradeLevel ?? 5, volume: node.volume === "下册" || node.volume === "全一册" ? node.volume : "上册" };
}
export function draftBody(draft: NodeDraft): KnowledgeCreate {
  return { nodeType: draft.nodeType, parentId: draft.parentId, name: draft.name, sortOrder: draft.sortOrder, status: draft.status,
    ...(draft.nodeType === "book" ? { subject: draft.subject.trim(), publisher: draft.publisher.trim(), edition: draft.edition.trim(), gradeLevel: draft.gradeLevel, volume: draft.volume } : {}),
    ...(draft.nodeType === "point" ? { contentScope: draft.contentScope, description: draft.description, boundary: draft.boundary,
      sourceRefs: draft.sourceRefs.filter((source) => source.title || source.url || source.location).map((source) => ({ ...source })) } : {}) };
}
export function draftMutable(draft: NodeDraft): KnowledgeWrite {
  const { nodeType: _type, parentId: _parent, subject: _subject, publisher: _publisher, edition: _edition, gradeLevel: _grade, volume: _volume, ...mutable } = draftBody(draft);
  return mutable;
}
const length = (value: string) => Array.from(value).length;
export function validateNodeDraft(draft: NodeDraft, nodes: KnowledgeNode[], editId = ""): string {
  if (!draft.name || length(draft.name) > 50 || /[\s\p{White_Space}/\\]/u.test(draft.name)) return "名称须为1—50个字符，不能包含空白或目录分隔符。";
  if (!Number.isInteger(draft.sortOrder) || draft.sortOrder < 1 || draft.sortOrder > 2_147_483_647) return "显示顺序须为有效的正整数。";
  if (draft.nodeType !== "book" && nodes.some((node) => node.id !== editId && node.parentId === draft.parentId && node.name === draft.name)) return "同一上级下已存在该名称，停用节点也保留名称。";
  if (draft.nodeType === "book") {
    if (!editId) { const subjectError = subjectWriteError(draft.subject); if (subjectError) return subjectError; }
    if (!draft.subject.trim() || length(draft.subject) > 50 || !draft.publisher.trim() || length(draft.publisher) > 100 || !draft.edition.trim() || length(draft.edition) > 100) return "请填写学科、出版社和教材版本，学科最多50字，其余最多100字。";
    if (!Number.isInteger(draft.gradeLevel) || draft.gradeLevel < 1 || draft.gradeLevel > 12) return "年级须为1—12的整数。";
    if (nodes.some((node) => node.id !== editId && node.nodeType === "book" && node.subject === draft.subject && node.publisher === draft.publisher && node.edition === draft.edition && node.gradeLevel === draft.gradeLevel && node.volume === draft.volume)) return "相同学科、出版社、版本、年级和册别的册书已存在。";
  }
  if (draft.nodeType === "point") {
    if (!draft.description.trim() || length(draft.description) > 2000 || length(draft.boundary) > 2000) return "考查说明须为1—2000个字符，内容边界最多2000个字符。";
    if (draft.sourceRefs.length > 20) return "来源最多20条。";
    for (const [index, source] of draft.sourceRefs.entries()) {
      if (!source.title && !source.url && !source.location) continue;
      if (!source.title || length(source.title) > 200 || !/^https?:\/\/[^\s]+$/.test(source.url) || length(source.url) > 2000 || length(source.location) > 200) return `第${index + 1}条来源须填写标题和有效HTTP(S)网址；标题、位置最多200字。`;
    }
  }
  return "";
}
