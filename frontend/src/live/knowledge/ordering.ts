import type { KnowledgeGroups, KnowledgeNode } from "./types";

/** A node's order is local to its parent; compare every ancestor before the node. */
export function knowledgePath(id: string, nodes: ReadonlyMap<string, KnowledgeNode>): KnowledgeNode[] {
  const path: KnowledgeNode[] = [], seen = new Set<string>();
  let node = nodes.get(id);
  while (node && path.length < 4 && !seen.has(node.id)) {
    path.unshift(node); seen.add(node.id);
    node = node.parentId ? nodes.get(node.parentId) : undefined;
  }
  return path;
}

export function compareKnowledgeIds(a: string, b: string, nodes: ReadonlyMap<string, KnowledgeNode>): number {
  const left = knowledgePath(a, nodes), right = knowledgePath(b, nodes);
  // Keep unresolved selections visible after the known directory, without discarding them.
  if (!left.length || !right.length) return Number(!left.length) - Number(!right.length) || a.localeCompare(b);
  for (let index = 0; index < Math.min(left.length, right.length); index++) {
    const first = left[index]!, second = right[index]!;
    const order = first.sortOrder - second.sortOrder || first.id.localeCompare(second.id);
    if (order) return order;
  }
  return left.length - right.length || a.localeCompare(b);
}

/** Presentation only: callers retain their original membership array and snapshot. */
export function orderedKnowledgeIds(ids: readonly string[], nodes: ReadonlyMap<string, KnowledgeNode>): string[] {
  return [...ids].sort((a, b) => compareKnowledgeIds(a, b, nodes));
}

/** Use the supplied snapshot's own ancestry and ranks, never today's catalog metadata. */
export function orderedKnowledgeGroups(groups: KnowledgeGroups): KnowledgeGroups {
  const nodes = new Map(Object.values(groups).flat().map((node) => [node.id, node]));
  const ordered = (items: KnowledgeNode[]) => [...items].sort((a, b) => compareKnowledgeIds(a.id, b.id, nodes));
  return { books: ordered(groups.books), units: ordered(groups.units), lessons: ordered(groups.lessons), points: ordered(groups.points) };
}
