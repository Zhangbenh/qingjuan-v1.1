import { describe, expect, it } from "vitest";
import { paperFilters, paperQuery } from "../src/live/papers/model";
import { studentFilters, listQuery } from "../src/live/learning/students/location";
import { taskFilters, toQuery } from "../src/live/tasks/model";
import { defaultGradeChoice, explicitGradeChoice, gradeChoiceQuery, parseGradeChoice, preferredTaughtClass, preferredTaughtGrade, taughtScopeFromClasses } from "../src/live/taught-scope";

const classRow = (id: string, gradeLevel: number) => ({
  id, name: `${gradeLevel}01`, schoolYear: "2026-2027", gradeLevel, classNumber: 1, managedBy: id, status: "active" as const,
  studentCount: 1, eligibleStudentCount: 1, updatedAt: "2026-12-01T00:00:00Z", allowedActions: ["read"] as ("read")[],
});

describe("任教年级默认与显式筛选保留", () => {
  it("单一年级默认该年级，多年级默认任教年级，无任教回退全部", () => {
    expect(defaultGradeChoice([5])).toEqual({ gradeLevel: 5 });
    expect(defaultGradeChoice([5, 6])).toEqual({ gradeScope: "teaching" });
    expect(defaultGradeChoice([])).toEqual({ gradeScope: "all" });
  });

  it("地址里写明全部或具体年级后，刷新不再套用默认任教范围", () => {
    expect(explicitGradeChoice({})).toBe(false);
    expect(explicitGradeChoice({ gradeScope: "all" })).toBe(true);
    expect(explicitGradeChoice({ gradeLevel: "5" })).toBe(true);
    expect(parseGradeChoice({ gradeScope: "all" })).toEqual({ gradeScope: "all" });
    expect(gradeChoiceQuery("")).toEqual({ gradeScope: "all" });
    expect(taskFilters({ status: "all", gradeScope: "all" })).toMatchObject({ status: "all", gradeScope: "all" });
    expect(toQuery(taskFilters({ status: "active", gradeLevel: "5" }))).toMatchObject({ status: "active", gradeLevel: "5" });
    expect(paperQuery(paperFilters({ gradeScope: "all" }))).toMatchObject({ gradeScope: "all" });
    expect(listQuery(studentFilters({ gradeScope: "teaching" }))).toMatchObject({ gradeScope: "teaching" });
  });

  it("班级和年级分析优先任教范围，没有任教时回退可见列表第一项", () => {
    const teaching = taughtScopeFromClasses([classRow("t1", 6), classRow("t2", 5)]);
    expect(teaching.grades).toEqual([5, 6]);
    expect(preferredTaughtGrade(teaching.grades, [4, 5, 6])).toBe(5);
    expect(preferredTaughtGrade([], [4, 5])).toBe(4);
    expect(preferredTaughtClass([{ id: "taught" }], [{ id: "visible" }])?.id).toBe("taught");
    expect(preferredTaughtClass([], [{ id: "visible" }])?.id).toBe("visible");
  });
});

