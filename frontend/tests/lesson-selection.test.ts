import { describe, expect, it } from "vitest";
import { lessonCheckState, mergeListedLessons, pointIdsAfterLessonTick, pointIdsAfterPointCount, pointIdsAfterUnitTick, unitCheckState } from "../src/live/papers/lesson-selection";
import { assemblyCatalogLessons, defaultAssemblyPointIds } from "../src/live/papers/scope-selection";
import type { KnowledgeNode } from "../src/live/knowledge/types";

const lessonPoints = ["p1", "p2", "p3"];
const usable = { p1: 2, p2: 0, p3: 4, other: 3 };

function node(partial: Partial<KnowledgeNode> & Pick<KnowledgeNode, "id" | "nodeType" | "name">): KnowledgeNode {
  return { parentId: null, status: "active", sortOrder: 1, effectiveActive: true, selectable: true, ...partial };
}

describe("自动组卷课时勾选", () => {
  it("这一课只要还有选中的知识点就显示勾选，一个都没选才显示未选", () => {
    expect(lessonCheckState(lessonPoints, ["p1", "p2", "p3", "other"])).toBe("checked");
    expect(lessonCheckState(lessonPoints, ["p1", "other"])).toBe("checked");
    expect(lessonCheckState(lessonPoints, ["other"])).toBe("unchecked");
  });

  it("暂无题目的知识点没被选上时，课时仍显示勾选", () => {
    expect(lessonCheckState(lessonPoints, ["p1", "p3"])).toBe("checked");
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

  it("未勾选课时里把知识点题数加到大于0会选上该点，调回0不取消选中", () => {
    expect(pointIdsAfterPointCount(["other"], "p1", 1)).toEqual(["other", "p1"]);
    expect(lessonCheckState(lessonPoints, ["other", "p1"])).toBe("checked");
    expect(pointIdsAfterPointCount(["other", "p1"], "p1", 0)).toEqual(["other", "p1"]);
    expect(lessonCheckState(lessonPoints, ["other", "p1"])).toBe("checked");
    expect(pointIdsAfterPointCount(["other"], "p1", 0)).toEqual(["other"]);
  });
});

describe("自动组卷单元勾选", () => {
  it("单元只看课时勾选框：全部勾选为勾选，全部未选为未选，其余为半选", () => {
    expect(unitCheckState(["checked", "checked"])).toBe("checked");
    expect(unitCheckState(["unchecked", "unchecked"])).toBe("unchecked");
    expect(unitCheckState(["checked", "unchecked"])).toBe("partial");
  });

  it("重新勾选含暂无题目知识点的课时后，只要每课都显示勾选，单元仍为勾选", () => {
    const lessonA = lessonCheckState(["p1", "p2"], ["p1"]);
    const lessonB = lessonCheckState(["p3"], ["p3"]);
    expect(lessonA).toBe("checked");
    expect(lessonB).toBe("checked");
    expect(unitCheckState([lessonA, lessonB])).toBe("checked");
  });

  it("勾选单元会选中全部知识点，取消后这些知识点离开但可再勾回来", () => {
    expect(pointIdsAfterUnitTick(["other"], ["p1", "p2"], true)).toEqual(["other", "p1", "p2"]);
    expect(pointIdsAfterUnitTick(["p1", "p2", "other"], ["p1", "p2"], false)).toEqual(["other"]);
    expect(pointIdsAfterUnitTick(["p1", "other"], ["p1", "p2"], true)).toEqual(["other", "p1", "p2"]);
  });

  it("点击半选单元会变成全选，而不是取消", () => {
    const lessonStates = ["checked", "unchecked"] as const;
    expect(unitCheckState(lessonStates)).toBe("partial");
    const next = pointIdsAfterUnitTick(["p1", "other"], ["p1", "p2", "p3"], unitCheckState(lessonStates) !== "checked");
    expect(next).toEqual(["other", "p1", "p2", "p3"]);
    expect(unitCheckState(["checked", "checked"])).toBe("checked");
  });
});

describe("自动组卷目录和默认勾选", () => {
  const book = node({ id: "book-5", nodeType: "book", name: "五年级上册", subject: "科学", gradeLevel: 5, sortOrder: 1 });
  const bookB = node({ id: "book-5b", nodeType: "book", name: "五年级下册", subject: "科学", gradeLevel: 5, sortOrder: 2 });
  const book6 = node({ id: "book-6", nodeType: "book", name: "六年级上册", subject: "科学", gradeLevel: 6, sortOrder: 3 });
  const unit1 = node({ id: "unit-1", nodeType: "unit", name: "微小世界", parentId: book.id, sortOrder: 1 });
  const unit2 = node({ id: "unit-2", nodeType: "unit", name: "运动和力", parentId: bookB.id, sortOrder: 1 });
  const unit6 = node({ id: "unit-6", nodeType: "unit", name: "六年级单元", parentId: book6.id, sortOrder: 1 });
  const lesson1 = node({ id: "lesson-1", nodeType: "lesson", name: "第1课", parentId: unit1.id, sortOrder: 1 });
  const lesson2 = node({ id: "lesson-2", nodeType: "lesson", name: "第2课", parentId: unit1.id, sortOrder: 2 });
  const lessonB = node({ id: "lesson-b", nodeType: "lesson", name: "下册课", parentId: unit2.id, sortOrder: 1 });
  const lesson6 = node({ id: "lesson-6", nodeType: "lesson", name: "六年级课", parentId: unit6.id, sortOrder: 1 });
  const inactiveLesson = node({ id: "lesson-x", nodeType: "lesson", name: "停用课", parentId: unit1.id, sortOrder: 3, status: "inactive", effectiveActive: false });
  const point1 = node({ id: "point-1", nodeType: "point", name: "观察", parentId: lesson1.id, sortOrder: 1 });
  const point2 = node({ id: "point-2", nodeType: "point", name: "放大", parentId: lesson2.id, sortOrder: 1 });
  const pointB = node({ id: "point-b", nodeType: "point", name: "下册点", parentId: lessonB.id, sortOrder: 1 });
  const point6 = node({ id: "point-6", nodeType: "point", name: "六年级点", parentId: lesson6.id, sortOrder: 1 });
  const inactivePoint = node({ id: "point-x", nodeType: "point", name: "停用点", parentId: inactiveLesson.id, sortOrder: 1, status: "inactive", effectiveActive: false });
  const catalog = [book, bookB, book6, unit1, unit2, unit6, lesson1, lesson2, lessonB, lesson6, inactiveLesson, point1, point2, pointB, point6, inactivePoint];

  it("五年级试卷列出本年级全部课时，包括尚未勾选的课时，并排除其他年级", () => {
    expect(assemblyCatalogLessons(catalog, "科学", 5).map((item) => item.lessonId)).toEqual(["lesson-1", "lesson-2", "lesson-b"]);
    expect(assemblyCatalogLessons(catalog, "科学", 5).some((item) => item.lessonId === "lesson-x")).toBe(false);
    expect(defaultAssemblyPointIds(catalog, "科学", 5)).toEqual(["point-1", "point-2", "point-b"]);
  });

  it("同年级多册都会默认勾选，六年级内容不会进入五年级列表", () => {
    const listed = assemblyCatalogLessons(catalog, "科学", 5);
    expect(new Set(listed.map((item) => item.bookId))).toEqual(new Set(["book-5", "book-5b"]));
    expect(listed.some((item) => item.lessonId === "lesson-6")).toBe(false);
  });
});
