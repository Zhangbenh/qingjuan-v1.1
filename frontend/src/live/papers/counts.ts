import { compareKnowledgeIds } from "../knowledge/ordering";
import type { KnowledgeNode } from "../knowledge/types";
import type { DraftPaperItem } from "./types";

export interface CountRow { id: string; name: string; count: number }

export function paperKnowledgeCounts(items: DraftPaperItem[]) {
  const units = new Map<string, CountRow>();
  const lessons = new Map<string, CountRow>();
  const nodes = new Map<string, KnowledgeNode>();
  for (const item of items) {
    const groups = item.question.content.knowledgeGroups;
    for (const node of [...(groups?.books ?? []), ...(groups?.units ?? []), ...(groups?.lessons ?? [])]) nodes.set(node.id, node);
    const seenUnits = new Set<string>();
    const seenLessons = new Set<string>();
    for (const unit of groups?.units ?? []) {
      if (seenUnits.has(unit.id)) continue;
      seenUnits.add(unit.id);
      const row = units.get(unit.id) ?? { id: unit.id, name: unit.name, count: 0 };
      row.count += 1;
      units.set(unit.id, row);
    }
    for (const lesson of groups?.lessons ?? []) {
      if (seenLessons.has(lesson.id)) continue;
      seenLessons.add(lesson.id);
      const row = lessons.get(lesson.id) ?? { id: lesson.id, name: lesson.name, count: 0 };
      row.count += 1;
      lessons.set(lesson.id, row);
    }
  }
  const ordered = (rows: CountRow[]) => [...rows].sort((a, b) => compareKnowledgeIds(a.id, b.id, nodes));
  return {
    totalQuestions: items.length,
    units: ordered([...units.values()]),
    lessons: ordered([...lessons.values()]),
  };
}

export interface StickyAutoPoint {
  pointId: string;
  usableCount: number;
  floor: number;
}

export function takeFromLargestAuto(
  counts: Record<string, number>,
  autoIds: readonly string[],
  amount: number,
  floorOf: (pointId: string) => number,
) {
  const next = { ...counts };
  let left = Math.max(0, Math.floor(amount));
  while (left > 0) {
    let best: string | null = null;
    let bestCount = -1;
    for (const pointId of autoIds) {
      const count = next[pointId] ?? 0;
      if (count <= floorOf(pointId)) continue;
      if (count > bestCount) {
        best = pointId;
        bestCount = count;
      }
    }
    if (!best) break;
    next[best] = (next[best] ?? 0) - 1;
    left -= 1;
  }
  return { counts: next, taken: Math.max(0, Math.floor(amount)) - left };
}

export function giveToAutoPreferUsable(
  counts: Record<string, number>,
  autoIds: readonly string[],
  amount: number,
  usableOf: (pointId: string) => number,
) {
  const next = { ...counts };
  let left = Math.max(0, Math.floor(amount));
  while (left > 0) {
    let best: string | null = null;
    let bestUsable = -1;
    let bestAssigned = Number.POSITIVE_INFINITY;
    for (const pointId of autoIds) {
      const usable = usableOf(pointId);
      const assigned = next[pointId] ?? 0;
      if (assigned >= usable) continue;
      if (usable > bestUsable || (usable === bestUsable && assigned < bestAssigned)) {
        best = pointId;
        bestUsable = usable;
        bestAssigned = assigned;
      }
    }
    if (!best) break;
    next[best] = (next[best] ?? 0) + 1;
    left -= 1;
  }
  return { counts: next, given: Math.max(0, Math.floor(amount)) - left };
}

export function allocateByUsable(points: readonly StickyAutoPoint[], total: number) {
  const counts: Record<string, number> = {};
  for (const point of points) counts[point.pointId] = Math.min(point.usableCount, Math.max(0, point.floor));
  const eligible = points.filter((point) => point.usableCount > 0);
  let remaining = Math.max(0, Math.floor(total) - Object.values(counts).reduce((sum, value) => sum + value, 0));
  if (remaining <= 0 || !eligible.length) return counts;
  if (Math.floor(total) < eligible.length) {
    const chosen = [...eligible].sort((left, right) => right.usableCount - left.usableCount || left.pointId.localeCompare(right.pointId)).slice(0, Math.floor(total));
    const picked = new Set(chosen.map((point) => point.pointId));
    for (const point of eligible) counts[point.pointId] = picked.has(point.pointId) ? Math.max(1, counts[point.pointId] ?? 0) : (counts[point.pointId] ?? 0);
    return counts;
  }
  for (const point of eligible) {
    if ((counts[point.pointId] ?? 0) < 1 && point.usableCount >= 1) {
      counts[point.pointId] = 1;
      remaining -= 1;
    }
  }
  return giveToAutoPreferUsable(counts, eligible.map((point) => point.pointId), remaining, (pointId) => points.find((point) => point.pointId === pointId)?.usableCount ?? 0).counts;
}

export function paperStepState(input: { itemCount: number; dirty: boolean; isNew: boolean; saved: boolean; published: boolean }) {
  const selecting = input.itemCount === 0;
  const adjusting = input.itemCount > 0 && (input.dirty || input.isNew || !input.saved);
  const readyToPublish = input.itemCount > 0 && !input.dirty && input.saved && !input.published;
  return [
    { key: "select", label: "选题", current: selecting, done: input.itemCount > 0 },
    { key: "adjust", label: "调整顺序和分值", current: adjusting, done: input.itemCount > 0 && !adjusting },
    { key: "save", label: "保存", current: false, done: input.saved && !input.dirty },
    { key: "publish", label: "发布", current: readyToPublish || input.published, done: input.published },
  ];
}
