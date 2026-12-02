import type { StudentReviewItem } from "./types";

export interface StudentReviewGroup {
  key: string;
  name: string;
  order: number;
  items: StudentReviewItem[];
}

interface StudentReviewLesson {
  key: string;
  name: string;
  order: number;
  groups: StudentReviewGroup[];
}

export interface StudentReviewUnit {
  key: string;
  name: string;
  order: number;
  lessons: StudentReviewLesson[];
}

const last = Number.MAX_SAFE_INTEGER;
const inCurriculumOrder = (a: { order: number }, b: { order: number }) => a.order - b.order;

export function buildReviewDirectory(items: readonly StudentReviewItem[]): StudentReviewUnit[] {
  const units = new Map<string, StudentReviewUnit>();
  const lessons = new Map<string, StudentReviewLesson>();
  const groups = new Map<string, StudentReviewGroup>();
  const unclassified: StudentReviewGroup = { key: "unclassified", name: "未标注考点", order: last, items: [] };

  for (const item of items) {
    if (!item.knowledgePoints.length) unclassified.items.push(item);
    for (const { id, name, lessonName, path } of item.knowledgePoints) {
      const unitKey = path?.unitId ?? "unclassified-unit";
      let unit = units.get(unitKey);
      if (!unit) {
        unit = { key: unitKey, name: path?.unitName ?? "未标注单元", order: path?.unitOrder ?? last, lessons: [] };
        units.set(unitKey, unit);
      }

      const lessonKey = `${unitKey}-${path?.lessonId ?? lessonName}`;
      let lesson = lessons.get(lessonKey);
      if (!lesson) {
        lesson = { key: lessonKey, name: lessonName, order: path?.lessonOrder ?? last, groups: [] };
        lessons.set(lessonKey, lesson);
        unit.lessons.push(lesson);
      }

      const groupKey = path ? `${lessonKey}-${id}` : id;
      let group = groups.get(groupKey);
      if (!group) {
        group = { key: groupKey, name, order: path?.pointOrder ?? last, items: [] };
        groups.set(groupKey, group);
        lesson.groups.push(group);
      }
      group.items.push(item);
    }
  }

  const ordered = [...units.values()].sort(inCurriculumOrder);
  for (const unit of ordered) {
    unit.lessons.sort(inCurriculumOrder);
    for (const lesson of unit.lessons) lesson.groups.sort(inCurriculumOrder);
  }
  if (unclassified.items.length) {
    ordered.push({
      key: "unclassified", name: "", order: last,
      lessons: [{ key: "unclassified", name: "", order: last, groups: [unclassified] }],
    });
  }
  return ordered;
}

export function reviewQuestionAnchor(group: StudentReviewGroup, item: StudentReviewItem) {
  return `review-question-${group.key}-${item.question.paperItemId}`;
}
