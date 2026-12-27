export type LessonCheckState = "checked" | "unchecked";
export type UnitCheckState = "checked" | "partial" | "unchecked";

export function lessonCheckState(lessonPointIds: readonly string[], selectedPointIds: readonly string[]): LessonCheckState {
  if (!lessonPointIds.length) return "unchecked";
  const selected = new Set(selectedPointIds);
  return lessonPointIds.some((id) => selected.has(id)) ? "checked" : "unchecked";
}

export function unitCheckState(lessonStates: readonly LessonCheckState[]): UnitCheckState {
  if (!lessonStates.length) return "unchecked";
  const checked = lessonStates.filter((state) => state === "checked").length;
  if (!checked) return "unchecked";
  if (checked === lessonStates.length) return "checked";
  return "partial";
}

export function pointIdsAfterUnitTick(
  currentPointIds: readonly string[],
  unitPointIds: readonly string[],
  checked: boolean,
) {
  const unit = new Set(unitPointIds);
  const next = currentPointIds.filter((id) => !unit.has(id));
  if (checked) next.push(...unitPointIds);
  return next;
}

export function pointIdsAfterPointCount(
  currentPointIds: readonly string[],
  pointId: string,
  count: number,
) {
  if (count > 0 && !currentPointIds.includes(pointId)) return [...currentPointIds, pointId];
  return [...currentPointIds];
}

export function pointIdsAfterLessonTick(
  currentPointIds: readonly string[],
  lessonPointIds: readonly string[],
  checked: boolean,
  usableByPoint: Readonly<Record<string, number>>,
) {
  const lesson = new Set(lessonPointIds);
  const next = currentPointIds.filter((id) => !lesson.has(id));
  if (checked) {
    for (const id of lessonPointIds) {
      if ((usableByPoint[id] ?? 0) > 0) next.push(id);
    }
  }
  return next;
}

export function mergeListedLessons<T extends { lessonId: string }>(
  selected: readonly T[],
  retained: readonly T[],
  order: (left: T, right: T) => number,
) {
  const byId = new Map<string, T>();
  for (const lesson of retained) byId.set(lesson.lessonId, lesson);
  for (const lesson of selected) byId.set(lesson.lessonId, lesson);
  return [...byId.values()].sort(order);
}
