import { knowledgePath } from "./ordering";
import type { KnowledgeNode } from "./types";

export interface KnowledgePickerRules {
  filterMode: boolean;
  subject?: string;
  bookId?: string;
  availableIds: ReadonlySet<string>;
}

export function sameKnowledgeSelection(left: readonly string[], right: readonly string[]): boolean {
  const first = new Set(left), second = new Set(right);
  return first.size === second.size && [...first].every((id) => second.has(id));
}

export function canAddKnowledgeNode(id: string, nodes: ReadonlyMap<string, KnowledgeNode>, rules: KnowledgePickerRules): boolean {
  const node = nodes.get(id), path = knowledgePath(id, nodes), book = path[0];
  // Snapshot fallback nodes preserve an existing selection, but cannot authorize a new one.
  if (!node || !rules.availableIds.has(id) || book?.nodeType !== "book" || (rules.subject && book.subject !== rules.subject) || (rules.bookId && book.id !== rules.bookId)) return false;
  if (rules.filterMode) return true;
  return node.nodeType === "point" && node.selectable && node.effectiveActive && path.length === 4
    && path.every((item) => rules.availableIds.has(item.id) && item.status === "active" && item.effectiveActive);
}

export function canChangeKnowledgeSelection(current: readonly string[], next: readonly string[], nodes: ReadonlyMap<string, KnowledgeNode>, rules: KnowledgePickerRules): boolean {
  const original = new Set(current), final = new Set(next);
  return final.size <= 20 && [...final].every((id) => original.has(id) || canAddKnowledgeNode(id, nodes, rules));
}
