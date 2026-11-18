export type KnowledgeNodeType = "book" | "unit" | "lesson" | "point";
import { orderedKnowledgeGroups } from "./ordering";
export { orderedKnowledgeGroups, orderedKnowledgeIds } from "./ordering";
export interface KnowledgeNode {
  id: string; nodeType: KnowledgeNodeType; parentId: string | null; name: string;
  status: "active" | "inactive"; sortOrder: number; effectiveActive: boolean; selectable: boolean;
  subject?: string | null; publisher?: string | null; edition?: string | null;
  gradeLevel?: number | null; volume?: string | null;
  createdAt?: string; updatedAt?: string; description?: string | null; boundary?: string | null; sourceRefs?: { title: string; url: string; location: string }[] | null;
  contentScope?: "textbook" | "textbook_extension" | "project_extension" | null;
}
export interface KnowledgeGroups { books: KnowledgeNode[]; units: KnowledgeNode[]; lessons: KnowledgeNode[]; points: KnowledgeNode[] }
export interface KnowledgeList { items: KnowledgeNode[]; permissions: { canManage: boolean } }
export interface KnowledgeQuestionCounts { active: number; archived: number; total: number; draft?: number }
export interface KnowledgeUsage {
  nodeId: string; nodeUpdatedAt: string; asOf: string; coveredPointCount: number; selectablePointCount: number;
  myQuestions: KnowledgeQuestionCounts; catalogQuestions: KnowledgeQuestionCounts | null;
}
export type KnowledgeScope = "textbook" | "textbook_extension" | "project_extension";
export interface KnowledgeWrite {
  name: string; sortOrder: number; status: "active" | "inactive";
  contentScope?: KnowledgeScope; description?: string; boundary?: string;
  sourceRefs?: { title: string; url: string; location: string }[];
}
export interface KnowledgeCreate extends KnowledgeWrite {
  nodeType: KnowledgeNodeType; parentId: string | null;
  subject?: string; publisher?: string; edition?: string; gradeLevel?: number; volume?: "上册" | "下册" | "全一册";
}
export const emptyKnowledgeGroups = (): KnowledgeGroups => ({ books: [], units: [], lessons: [], points: [] });
export const knowledgeGroupLabels = { books: "年级册书", units: "单元", lessons: "课时", points: "具体知识点" } as const;
export const validKnowledgeId = (value: unknown): value is string => typeof value === "string" && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(value);
export function nodeContext(node: KnowledgeNode, nodes: Map<string, KnowledgeNode>): string {
  const parts: string[] = []; let current: KnowledgeNode | undefined = node, book: KnowledgeNode | undefined;
  while (current && parts.length < 4) { parts.unshift(current.name); if (current.nodeType === "book") book = current; current = current.parentId ? nodes.get(current.parentId) : undefined; }
  return parts.join(" · ") + (book?.edition ? `（${book.publisher ?? ""}${book.edition}）` : "");
}
export function groupsForPoints(ids: string[], nodes: Map<string, KnowledgeNode>): KnowledgeGroups {
  const groups = emptyKnowledgeGroups(), seen = new Set<string>();
  const keys = { book: "books", unit: "units", lesson: "lessons", point: "points" } as const;
  for (const id of ids) { let node = nodes.get(id), depth = 0; while (node && depth++ < 4) { if (!seen.has(node.id)) { groups[keys[node.nodeType]].push(node); seen.add(node.id); } node = node.parentId ? nodes.get(node.parentId) : undefined; } }
  return orderedKnowledgeGroups(groups);
}
export function groupTags(groups: KnowledgeGroups): string[] { return [...new Set(Object.values(groups).flat().map((node) => node.name))]; }

/** Legacy snapshots remain byte-for-byte unchanged; only their visible labels omit whitespace. */
export const displayKnowledgeTag = (value: string) => value.replace(/[\s\p{White_Space}]/gu, "");
