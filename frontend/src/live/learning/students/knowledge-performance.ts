import type { KnowledgePerformanceView, StudentKnowledgePerformance } from "./types";

export const performanceViews = {
  unit: { label: "单元表现", name: "单元" },
  lesson: { label: "课时表现", name: "课时" },
  point: { label: "知识点表现", name: "知识点" },
} as const;

export function isPerformanceView(value: unknown): value is KnowledgePerformanceView {
  return value === "unit" || value === "lesson" || value === "point";
}

/** Use the server's aggregates directly; never sum descendant rows again. */
export function performanceRows(nodes: StudentKnowledgePerformance[], view: KnowledgePerformanceView): StudentKnowledgePerformance[] {
  return nodes.filter(node => node.nodeType === view);
}

/** Frozen ancestor names provide context for distinct nodes with the same name. */
export function ancestorNames(nodes: StudentKnowledgePerformance[], node: StudentKnowledgePerformance): string[] {
  const byId = new Map(nodes.map(item => [item.nodeId, item]));
  const seen = new Set([node.nodeId]), names: string[] = [];
  let parentId = node.parentId;
  while (parentId && !seen.has(parentId)) {
    seen.add(parentId);
    const parent = byId.get(parentId);
    if (!parent) break;
    names.unshift(parent.name);
    parentId = parent.parentId;
  }
  return names;
}
