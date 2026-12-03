import type { KnowledgePerformanceView, StudentKnowledgePerformance } from "./types";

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

export function indexKnowledgeNodes(nodes: StudentKnowledgePerformance[]) {
  const byId = new Map(nodes.map(node => [node.nodeId, node]));
  const byParent = new Map<string | null, StudentKnowledgePerformance[]>();
  const ordered = [...nodes].sort((a, b) => a.sortOrder - b.sortOrder || a.nodeId.localeCompare(b.nodeId));
  for (const node of ordered) {
    const siblings = byParent.get(node.parentId);
    if (siblings) siblings.push(node);
    else byParent.set(node.parentId, [node]);
  }
  return { byId, byParent };
}
