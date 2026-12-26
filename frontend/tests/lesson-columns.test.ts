import { describe, expect, it } from "vitest";
import { layoutLessonColumns } from "../src/live/papers/lesson-columns";

function lessons(count: number, pointCount = 1) {
  return Array.from({ length: count }, (_, index) => ({
    lessonId: `lesson-${index + 1}`,
    points: Array.from({ length: pointCount }, (_, point) => `point-${index + 1}-${point + 1}`),
  }));
}

function names(items: { kind: string; lesson: { lessonId: string } }[]) {
  return items.map((item) => `${item.kind}:${item.lesson.lessonId}`);
}

describe("自动组卷课时双列", () => {
  it("收起时按左右配对，奇数课落在左列", () => {
    const columns = layoutLessonColumns(lessons(7), new Set());
    expect(names(columns.left)).toEqual([
      "lesson:lesson-1",
      "lesson:lesson-3",
      "lesson:lesson-5",
      "lesson:lesson-7",
    ]);
    expect(names(columns.right)).toEqual([
      "lesson:lesson-2",
      "lesson:lesson-4",
      "lesson:lesson-6",
    ]);
  });

  it("展开第1课后，知识点留在左列，右列接着排第2到第6课，第7课回到左列", () => {
    const columns = layoutLessonColumns(lessons(7, 5), new Set(["lesson-1"]));
    expect(names(columns.left)).toEqual([
      "lesson:lesson-1",
      "points:lesson-1",
      "lesson:lesson-7",
    ]);
    expect(names(columns.right)).toEqual([
      "lesson:lesson-2",
      "lesson:lesson-3",
      "lesson:lesson-4",
      "lesson:lesson-5",
      "lesson:lesson-6",
    ]);
  });

  it("展开右列课时时，后续课时改到左列填空", () => {
    const columns = layoutLessonColumns(lessons(7, 4), new Set(["lesson-2"]));
    expect(names(columns.right)).toEqual([
      "lesson:lesson-2",
      "points:lesson-2",
      "lesson:lesson-7",
    ]);
    expect(names(columns.left)).toEqual([
      "lesson:lesson-1",
      "lesson:lesson-3",
      "lesson:lesson-4",
      "lesson:lesson-5",
      "lesson:lesson-6",
    ]);
  });
});
