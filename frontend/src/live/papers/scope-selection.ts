import { compareKnowledgeIds, knowledgePath } from "../knowledge/ordering";
import { displayKnowledgeTag, type KnowledgeNode } from "../knowledge/types";

export interface ScopeTag { id: string; label: string; kind: "book" | "unit" | "lesson" }

export function catalogMap(nodes: readonly KnowledgeNode[]) {
  return new Map(nodes.map((node) => [node.id, node]));
}

export function isActivePath(id: string, nodes: ReadonlyMap<string, KnowledgeNode>) {
  const path = knowledgePath(id, nodes);
  return path.length >= 3 && path.every((node) => node.status === "active" && node.effectiveActive);
}

export function descendantLessons(id: string, nodes: ReadonlyMap<string, KnowledgeNode>, activeOnly = true) {
  const lessons: KnowledgeNode[] = [];
  for (const node of nodes.values()) {
    if (node.nodeType !== "lesson") continue;
    const path = knowledgePath(node.id, nodes);
    if (!path.some((item) => item.id === id)) continue;
    if (activeOnly && !isActivePath(node.id, nodes)) continue;
    lessons.push(node);
  }
  return lessons.sort((a, b) => compareKnowledgeIds(a.id, b.id, nodes));
}

export function lessonsFromCheckedKeys(keys: readonly string[], nodes: ReadonlyMap<string, KnowledgeNode>) {
  const selected = new Set<string>();
  for (const key of keys) {
    const node = nodes.get(key);
    if (!node) continue;
    if (node.nodeType === "lesson") {
      if (isActivePath(node.id, nodes)) selected.add(node.id);
      continue;
    }
    if (node.nodeType === "book" || node.nodeType === "unit") {
      for (const lesson of descendantLessons(node.id, nodes, true)) selected.add(lesson.id);
    }
  }
  return [...selected].sort((a, b) => compareKnowledgeIds(a, b, nodes));
}

export function applyScopeTick(
  currentLessonIds: readonly string[],
  nodeId: string,
  checked: boolean,
  nodes: ReadonlyMap<string, KnowledgeNode>,
) {
  const next = new Set(currentLessonIds.filter((id) => isActivePath(id, nodes)));
  const node = nodes.get(nodeId);
  if (!node) return [...next];
  const targets = node.nodeType === "lesson" ? [node] : descendantLessons(nodeId, nodes, true);
  for (const lesson of targets) {
    if (checked) {
      if (isActivePath(lesson.id, nodes)) next.add(lesson.id);
    } else next.delete(lesson.id);
  }
  return [...next].sort((a, b) => compareKnowledgeIds(a, b, nodes));
}

export function collapsedScopeTags(lessonIds: readonly string[], nodes: ReadonlyMap<string, KnowledgeNode>): ScopeTag[] {
  const selected = new Set(lessonIds);
  const tags: ScopeTag[] = [];
  const books = [...nodes.values()].filter((node) => node.nodeType === "book").sort((a, b) => compareKnowledgeIds(a.id, b.id, nodes));
  for (const book of books) {
    const bookLessons = descendantLessons(book.id, nodes, true);
    if (bookLessons.length && bookLessons.every((lesson) => selected.has(lesson.id))) {
      tags.push({ id: book.id, label: displayKnowledgeTag(book.name), kind: "book" });
      continue;
    }
    const units = [...nodes.values()].filter((node) => node.nodeType === "unit" && node.parentId === book.id)
      .sort((a, b) => compareKnowledgeIds(a.id, b.id, nodes));
    for (const unit of units) {
      const unitLessons = descendantLessons(unit.id, nodes, true);
      const ticked = unitLessons.filter((lesson) => selected.has(lesson.id));
      if (!ticked.length) continue;
      if (unitLessons.length && ticked.length === unitLessons.length) {
        tags.push({ id: unit.id, label: displayKnowledgeTag(unit.name), kind: "unit" });
      } else {
        for (const lesson of ticked) tags.push({ id: lesson.id, label: displayKnowledgeTag(lesson.name), kind: "lesson" });
      }
    }
  }
  return tags;
}

export function scopeBoxLabel(lessonIds: readonly string[], nodes: ReadonlyMap<string, KnowledgeNode>) {
  const selected = new Set(lessonIds);
  if (!selected.size) return "";
  const books = [...nodes.values()].filter((node) => node.nodeType === "book").sort((a, b) => compareKnowledgeIds(a.id, b.id, nodes));
  const touched = books.map((book) => {
    const lessons = descendantLessons(book.id, nodes, true);
    return { book, total: lessons.length, count: lessons.filter((lesson) => selected.has(lesson.id)).length };
  }).filter((item) => item.count > 0);
  if (!touched.length) return "";
  const chosen = touched.reduce((sum, item) => sum + item.count, 0);
  const total = touched.reduce((sum, item) => sum + item.total, 0);
  if (touched.length === 1) {
    const item = touched[0]!;
    const name = displayKnowledgeTag(item.book.name);
    return item.count === item.total ? name : `${name}（${item.count}/${item.total}课时）`;
  }
  return `${displayKnowledgeTag(touched[0]!.book.name)}等${touched.length}册（${chosen}/${total}课时）`;
}

export function scopeSummary(lessonIds: readonly string[], nodes: ReadonlyMap<string, KnowledgeNode>, usableCount: number) {
  const selected = new Set(lessonIds);
  let fullUnits = 0, partialUnits = 0;
  const units = [...nodes.values()].filter((node) => node.nodeType === "unit");
  for (const unit of units) {
    const unitLessons = descendantLessons(unit.id, nodes, true);
    const ticked = unitLessons.filter((lesson) => selected.has(lesson.id)).length;
    if (!ticked) continue;
    if (ticked === unitLessons.length) fullUnits += 1;
    else partialUnits += 1;
  }
  const unitCount = fullUnits + partialUnits;
  const unitText = partialUnits
    ? `${unitCount} 个单元（含部分选中）`
    : `${fullUnits} 个单元`;
  return `已选 ${unitText}、${selected.size} 个课时，可用 ${usableCount} 道题`;
}

export function allocationNotice(
  lessons: { lessonId: string; lessonName: string; unitName?: string; usableCount: number }[],
  counts: Record<string, number>,
  total: number | null,
) {
  const empty = lessons.filter((lesson) => lesson.usableCount <= 0);
  const eligible = lessons.filter((lesson) => lesson.usableCount > 0);
  const skipped = eligible.filter((lesson) => (counts[lesson.lessonId] ?? 0) <= 0);
  const parts: string[] = [];
  if (empty.length) parts.push(`${empty.length}个课时暂无可用题`);
  if (total != null && total < eligible.length && skipped.length) {
    parts.push(`${skipped.length}个课时未分到，至少需要${eligible.length}道`);
  }
  return parts.join("。");
}
