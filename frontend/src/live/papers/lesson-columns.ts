export type LessonColumnSide = "left" | "right";

export type LessonColumnItem<T> =
  | { kind: "lesson"; lesson: T; side: LessonColumnSide }
  | { kind: "points"; lesson: T; side: LessonColumnSide };

export function layoutLessonColumns<T extends { lessonId: string; points: readonly unknown[] }>(
  lessons: readonly T[],
  expanded: ReadonlySet<string>,
): { left: LessonColumnItem<T>[]; right: LessonColumnItem<T>[] } {
  const left: LessonColumnItem<T>[] = [];
  const right: LessonColumnItem<T>[] = [];
  let leftHeight = 0;
  let rightHeight = 0;
  let index = 0;
  let forced: LessonColumnSide | null = null;

  const columnOf = (side: LessonColumnSide) => (side === "left" ? left : right);
  const addHeight = (side: LessonColumnSide, amount: number) => {
    if (side === "left") leftHeight += amount;
    else rightHeight += amount;
  };
  const placeLesson = (lesson: T, side: LessonColumnSide) => {
    columnOf(side).push({ kind: "lesson", lesson, side });
    addHeight(side, 1);
  };
  const placePoints = (lesson: T, side: LessonColumnSide) => {
    columnOf(side).push({ kind: "points", lesson, side });
    addHeight(side, lesson.points.length);
  };
  const fillOtherColumn = (side: LessonColumnSide, count: number) => {
    const other: LessonColumnSide = side === "left" ? "right" : "left";
    let filled = 0;
    while (filled < count && index < lessons.length) {
      const next = lessons[index++]!;
      placeLesson(next, other);
      filled += 1;
      if (expanded.has(next.lessonId) && next.points.length) {
        placePoints(next, other);
        fillOtherColumn(other, next.points.length);
      }
    }
  };

  while (index < lessons.length) {
    const lesson = lessons[index++]!;
    const side: LessonColumnSide = forced ?? (leftHeight <= rightHeight ? "left" : "right");
    forced = null;
    placeLesson(lesson, side);
    if (!expanded.has(lesson.lessonId) || !lesson.points.length) continue;
    placePoints(lesson, side);
    fillOtherColumn(side, lesson.points.length);
    forced = side;
  }

  return { left, right };
}
