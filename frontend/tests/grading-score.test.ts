import { describe, expect, it } from "vitest";
import { MAX_SCORE_CENTS, precisionAllowed, precisionDigitLabels, precisionDigits, precisionScore, quickScoreChoices, scoreCents, scoreText } from "../src/live/grading/score-selection";

describe("阅卷选择式得分", () => {
  it("未选择与明确零分分开，合法小数用百分之一分精确转换", () => {
    expect(scoreCents("")).toBeNull();
    expect(scoreCents("0")).toBe(0);
    expect(scoreCents("0.29")).toBe(29);
    expect(scoreCents("2.75")).toBe(275);
    expect(scoreText(29)).toBe("0.29");
    expect(scoreText(250)).toBe("2.5");
    expect(scoreText(0)).toBe("0");
  });
  it.each(["-1", "0.001", "1e2", "NaN", "Infinity", " 1", "1 ", ".5", "999999.999", "1000000", "9007199254740993"])("拒绝非法或不可精确表示的候选 %s", value => {
    expect(scoreCents(value)).toBeNull();
  });
  it("小分值默认整数按钮并包含准确小数满分，半分是显式展开", () => {
    expect(quickScoreChoices(5).map(item => item.value)).toEqual(["0", "1", "2", "3", "4", "5"]);
    expect(quickScoreChoices(5).at(-1)?.label).toBe("满分5分");
    expect(quickScoreChoices(2.75).map(item => item.value)).toEqual(["0", "1", "2", "2.75"]);
    expect(quickScoreChoices(2.75, true).map(item => item.value)).toEqual(["0", "0.5", "1", "1.5", "2", "2.5", "2.75"]);
  });
  it("当前精确分保留为已选候选，不按默认整数或半分档舍入", () => {
    const choices = quickScoreChoices(5, false, "0.29");
    expect(choices.filter(item => item.value === "0.29")).toEqual([{ value: "0.29", label: "0.29分", isFull: false }]);
    expect(quickScoreChoices(5, true, "0.29").some(item => item.value === "0.29")).toBe(true);
    expect(quickScoreChoices(5, false, "5.01").some(item => item.value === "5.01")).toBe(false);
  });
  it("零满分与不足一分满分也能明确选择0和准确满分", () => {
    expect(quickScoreChoices(0)).toEqual([{ value: "0", label: "0分", isFull: true }]);
    expect(quickScoreChoices(0.29).map(item => item.value)).toEqual(["0", "0.29"]);
    expect(precisionDigits(0.29, "0.29")).toEqual([0, 2, 9]);
    expect(precisionAllowed(0.29, [0, 3, 0])).toBe(false);
  });
  it("大分值保持有界选项数量，按位选择覆盖六位整数和两位小数", () => {
    expect(quickScoreChoices(999999.99, true, "512345.67")).toHaveLength(3);
    expect(precisionDigitLabels(999999.99)).toEqual(["整数十万位", "整数万位", "整数千位", "整数百位", "整数十位", "整数个位", "十分位", "百分位"]);
    const digits = precisionDigits(999999.99, "512345.67");
    expect(digits).toEqual([5, 1, 2, 3, 4, 5, 6, 7]);
    expect(precisionScore(digits)).toBe("512345.67");
    expect(precisionAllowed(999999.99, digits)).toBe(true);
    expect(scoreCents("999999.99")).toBe(MAX_SCORE_CENTS);
  });
  it("精确选择覆盖0至2.75的每个合法百分之一分，不丢失任何档位", () => {
    for (let cents = 0; cents <= 275; cents++) {
      const value = scoreText(cents), digits = precisionDigits(2.75, value);
      expect(precisionScore(digits)).toBe(value);
      expect(precisionAllowed(2.75, digits)).toBe(true);
    }
    expect(precisionAllowed(2.75, [2, 7, 6])).toBe(false);
    expect(precisionAllowed(2.75, [3, 0, 0])).toBe(false);
  });
  it("非法位数和数字不会成为候选，超过满分时不能应用", () => {
    expect(precisionAllowed(5, [])).toBe(false);
    expect(precisionAllowed(5, [0, 5])).toBe(false);
    expect(precisionAllowed(5, [5, 0, 1])).toBe(false);
    expect(precisionAllowed(5, [0, 10, 0])).toBe(false);
    expect(() => precisionScore([0, -1, 0])).toThrow();
    expect(() => precisionScore([0, 0.5, 0])).toThrow();
    expect(() => scoreText(0.5)).toThrow();
    expect(() => quickScoreChoices(5.001)).toThrow();
  });
});
