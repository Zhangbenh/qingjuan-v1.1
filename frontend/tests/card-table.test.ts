import { describe, expect, it } from "vitest";
import { cardLabelList } from "../src/live/layout/card-table";

describe("手机表格卡片标签", () => {
  it("按表头顺序给每一格补标签，缺表头时留空", () => {
    expect(cardLabelList(["学生", "状态", "阅卷"], 3)).toEqual(["学生", "状态", "阅卷"]);
    expect(cardLabelList(["学生"], 3)).toEqual(["学生", "", ""]);
    expect(cardLabelList(["学生", "状态"], 0)).toEqual([]);
  });
});
