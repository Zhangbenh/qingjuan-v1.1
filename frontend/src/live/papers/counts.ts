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
