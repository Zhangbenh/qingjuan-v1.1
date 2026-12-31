import { compareKnowledgeIds, knowledgePath } from "../knowledge/ordering";
import { displayKnowledgeTag, type KnowledgeNode } from "../knowledge/types";
import { lessonCheckState, unitCheckState } from "./lesson-selection";

export interface ScopeTag { id: string; label: string; kind: "book" | "unit" | "lesson" | "point" }

export function catalogMap(nodes: readonly KnowledgeNode[]) {
  return new Map(nodes.map((node) => [node.id, node]));
}

export function paperAssemblyBooks(catalog: readonly KnowledgeNode[], subject: string, gradeLevel?: number | null) {
  const nodes = catalogMap(catalog);
  return catalog
    .filter((node) => node.nodeType === "book" && node.subject === subject && (gradeLevel == null || node.gradeLevel === gradeLevel))
    .sort((left, right) => compareKnowledgeIds(left.id, right.id, nodes));
}

export function defaultAssemblyPointIds(catalog: readonly KnowledgeNode[], subject: string, gradeLevel?: number | null) {
  const nodes = catalogMap(catalog);
  return pointsFromCheckedKeys(paperAssemblyBooks(catalog, subject, gradeLevel).map((book) => book.id), nodes);
}

export interface AssemblyCatalogLesson {
  lessonId: string;
  lessonName: string;
  unitId: string;
  unitName: string;
  bookId: string;
  bookName: string;
  pointIds: string[];
}

export function assemblyCatalogLessons(catalog: readonly KnowledgeNode[], subject: string, gradeLevel?: number | null): AssemblyCatalogLesson[] {
  const nodes = catalogMap(catalog);
  const lessons: AssemblyCatalogLesson[] = [];
  for (const book of paperAssemblyBooks(catalog, subject, gradeLevel)) {
    const units = catalog
      .filter((node) => node.nodeType === "unit" && node.parentId === book.id)
      .sort((left, right) => compareKnowledgeIds(left.id, right.id, nodes));
    for (const unit of units) {
      const unitLessons = catalog
        .filter((node) => node.nodeType === "lesson" && node.parentId === unit.id)
        .sort((left, right) => compareKnowledgeIds(left.id, right.id, nodes));
      for (const lesson of unitLessons) {
        const points = descendantPoints(lesson.id, nodes, true);
        if (!points.length && (lesson.status !== "active" || !lesson.effectiveActive)) continue;
        lessons.push({
          lessonId: lesson.id,
          lessonName: lesson.name,
          unitId: unit.id,
          unitName: unit.name,
          bookId: book.id,
          bookName: book.name,
          pointIds: points.map((point) => point.id),
        });
      }
    }
  }
  return lessons;
}

export function isActivePath(id: string, nodes: ReadonlyMap<string, KnowledgeNode>) {
  const path = knowledgePath(id, nodes);
  return path.length >= 3 && path.every((node) => node.status === "active" && node.effectiveActive);
}

export function descendantPoints(id: string, nodes: ReadonlyMap<string, KnowledgeNode>, activeOnly = true) {
  const points: KnowledgeNode[] = [];
  for (const node of nodes.values()) {
    if (node.nodeType !== "point") continue;
    const path = knowledgePath(node.id, nodes);
    if (!path.some((item) => item.id === id)) continue;
    if (activeOnly && !isActivePath(node.id, nodes)) continue;
    points.push(node);
  }
  return points.sort((a, b) => compareKnowledgeIds(a.id, b.id, nodes));
}

export function pointsFromCheckedKeys(keys: readonly string[], nodes: ReadonlyMap<string, KnowledgeNode>) {
  const selected = new Set<string>();
  for (const key of keys) {
    const node = nodes.get(key);
    if (!node) continue;
    if (node.nodeType === "point") {
      if (isActivePath(node.id, nodes)) selected.add(node.id);
      continue;
    }
    if (node.nodeType === "book" || node.nodeType === "unit" || node.nodeType === "lesson") {
      for (const point of descendantPoints(node.id, nodes, true)) selected.add(point.id);
    }
  }
  return [...selected].sort((a, b) => compareKnowledgeIds(a, b, nodes));
}

export function applyScopeTick(
  currentPointIds: readonly string[],
  nodeId: string,
  checked: boolean,
  nodes: ReadonlyMap<string, KnowledgeNode>,
) {
  const next = new Set(currentPointIds.filter((id) => isActivePath(id, nodes)));
  const node = nodes.get(nodeId);
  if (!node) return [...next];
  const targets = node.nodeType === "point" ? [node] : descendantPoints(nodeId, nodes, true);
  for (const point of targets) {
    if (checked) {
      if (isActivePath(point.id, nodes)) next.add(point.id);
    } else next.delete(point.id);
  }
  return [...next].sort((a, b) => compareKnowledgeIds(a, b, nodes));
}

export function collapsedScopeTags(pointIds: readonly string[], nodes: ReadonlyMap<string, KnowledgeNode>): ScopeTag[] {
  const selected = new Set(pointIds);
  const tags: ScopeTag[] = [];
  const books = [...nodes.values()].filter((node) => node.nodeType === "book").sort((a, b) => compareKnowledgeIds(a.id, b.id, nodes));
  for (const book of books) {
    const bookPoints = descendantPoints(book.id, nodes, true);
    if (bookPoints.length && bookPoints.every((point) => selected.has(point.id))) {
      tags.push({ id: book.id, label: displayKnowledgeTag(book.name), kind: "book" });
      continue;
    }
    const units = [...nodes.values()].filter((node) => node.nodeType === "unit" && node.parentId === book.id)
      .sort((a, b) => compareKnowledgeIds(a.id, b.id, nodes));
    for (const unit of units) {
      const unitPoints = descendantPoints(unit.id, nodes, true);
      const unitTicked = unitPoints.filter((point) => selected.has(point.id));
      if (!unitTicked.length) continue;
      if (unitPoints.length && unitTicked.length === unitPoints.length) {
        tags.push({ id: unit.id, label: displayKnowledgeTag(unit.name), kind: "unit" });
        continue;
      }
      const lessons = [...nodes.values()].filter((node) => node.nodeType === "lesson" && node.parentId === unit.id)
        .sort((a, b) => compareKnowledgeIds(a.id, b.id, nodes));
      for (const lesson of lessons) {
        const lessonPoints = descendantPoints(lesson.id, nodes, true);
        const lessonTicked = lessonPoints.filter((point) => selected.has(point.id));
        if (!lessonTicked.length) continue;
        if (lessonPoints.length && lessonTicked.length === lessonPoints.length) {
          tags.push({ id: lesson.id, label: displayKnowledgeTag(lesson.name), kind: "lesson" });
        } else {
          for (const point of lessonTicked) tags.push({ id: point.id, label: displayKnowledgeTag(point.name), kind: "point" });
        }
      }
    }
  }
  return tags;
}

export function scopeBoxLabel(pointIds: readonly string[], nodes: ReadonlyMap<string, KnowledgeNode>) {
  const selected = new Set(pointIds);
  if (!selected.size) return "";
  const books = [...nodes.values()].filter((node) => node.nodeType === "book").sort((a, b) => compareKnowledgeIds(a.id, b.id, nodes));
  const touched = books.map((book) => {
    const points = descendantPoints(book.id, nodes, true);
    return { book, total: points.length, count: points.filter((point) => selected.has(point.id)).length };
  }).filter((item) => item.count > 0);
  if (!touched.length) return "";
  const chosen = touched.reduce((sum, item) => sum + item.count, 0);
  const total = touched.reduce((sum, item) => sum + item.total, 0);
  if (touched.length === 1) {
    const item = touched[0]!;
    const name = displayKnowledgeTag(item.book.name);
    return item.count === item.total ? name : `${name}（${item.count}/${item.total}知识点）`;
  }
  return `${displayKnowledgeTag(touched[0]!.book.name)}等${touched.length}册（${chosen}/${total}知识点）`;
}

export function scopeSummary(pointIds: readonly string[], nodes: ReadonlyMap<string, KnowledgeNode>, usableCount: number) {
  const selected = new Set(pointIds);
  let fullUnits = 0, partialUnits = 0;
  const units = [...nodes.values()].filter((node) => node.nodeType === "unit");
  for (const unit of units) {
    const lessons = [...nodes.values()]
      .filter((node) => node.nodeType === "lesson" && node.parentId === unit.id)
      .map((lesson) => descendantPoints(lesson.id, nodes, true).map((point) => point.id))
      .filter((lessonPointIds) => lessonPointIds.length);
    const state = unitCheckState(lessons.map((lessonPointIds) => lessonCheckState(lessonPointIds, pointIds)));
    if (state === "unchecked") continue;
    if (state === "checked") fullUnits += 1;
    else partialUnits += 1;
  }
  const unitCount = fullUnits + partialUnits;
  const unitText = partialUnits
    ? `${unitCount} 个单元（含部分选中）`
    : `${fullUnits} 个单元`;
  return `已选 ${unitText}、${selected.size} 个知识点，可用 ${usableCount} 道题`;
}

export function allocationNotice(
  points: { pointId: string; pointName: string; lessonName?: string; unitName?: string; usableCount: number }[],
  counts: Record<string, number>,
  total: number | null,
) {
  const empty = points.filter((point) => point.usableCount <= 0);
  const eligible = points.filter((point) => point.usableCount > 0);
  const skipped = eligible.filter((point) => (counts[point.pointId] ?? 0) <= 0);
  const parts: string[] = [];
  if (empty.length) parts.push(`${empty.length}个知识点暂无可用题`);
  if (total != null && total < eligible.length && skipped.length) {
    parts.push(`${skipped.length}个知识点未分到，至少需要${eligible.length}道`);
  }
  return parts.join("。");
}

export function stickyTotalRaisedNotice(total: number) {
  return `总题数已改为 ${total}`;
}

export function stickyCapacityNotice(total: number) {
  return `可用题不足，最多 ${total} 道`;
}

export function stickyFixedFloorNotice(fixedSum: number, floors: number) {
  return floors > 0
    ? `已定知识点题数合计为${fixedSum}道，锁定题至少需要${floors}道，题目数量不能再少。`
    : `已定知识点题数合计为${fixedSum}道，题目数量不能再少。`;
}
