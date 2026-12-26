import { describe, expect, it } from "vitest";
import { lessonCheckState, mergeListedLessons, pointIdsAfterLessonTick } from "../src/live/papers/lesson-selection";

const lessonPoints = ["p1", "p2", "p3"];
const usable = { p1: 2, p2: 0, p3: 4, other: 3 };

describe("自动组卷课时勾选", () => {
  it("知识点全部选中时为全选，只选一部分时为半选", () => {
    expect(lessonCheckState(lessonPoints, ["p1", "p2", "p3", "other"])).toBe("checked");
    expect(lessonCheckState(lessonPoints, ["p1", "other"])).toBe("partial");
    expect(lessonCheckState(lessonPoints, ["other"])).toBe("unchecked");
  });

  it("取消勾选会去掉这一课的知识点，再勾回来只选有题的知识点", () => {
    const selected = ["p1", "p2", "p3", "other"];
    const cleared = pointIdsAfterLessonTick(selected, lessonPoints, false, usable);
    expect(cleared).toEqual(["other"]);
    expect(pointIdsAfterLessonTick(cleared, lessonPoints, true, usable)).toEqual(["other", "p1", "p3"]);
    expect(pointIdsAfterLessonTick(["p1", "other"], lessonPoints, true, usable)).toEqual(["other", "p1", "p3"]);
  });

  it("取消勾选后课时仍留在列表里，再勾回来后回到已选课时", () => {
    const selected = [{ lessonId: "lesson-2" }];
    const retained = [{ lessonId: "lesson-1" }, { lessonId: "lesson-2" }];
    const order = (left: { lessonId: string }, right: { lessonId: string }) => left.lessonId.localeCompare(right.lessonId);
    expect(mergeListedLessons(selected, retained, order).map((item) => item.lessonId)).toEqual(["lesson-1", "lesson-2"]);
    expect(mergeListedLessons([{ lessonId: "lesson-1" }, { lessonId: "lesson-2" }], [], order).map((item) => item.lessonId)).toEqual(["lesson-1", "lesson-2"]);
  });
});
