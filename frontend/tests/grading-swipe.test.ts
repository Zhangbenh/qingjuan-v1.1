import { describe, expect, it } from "vitest";
import { adjacentIndex, swipeDirection } from "../src/live/grading/grading-swipe";

describe("阅卷左右滑动", () => {
  const start = { x: 200, y: 300, t: 1000 };

  it("向左滑到下一份，向右滑回上一份", () => {
    expect(swipeDirection(start, { x: 120, y: 310, t: 1200 })).toBe("next");
    expect(swipeDirection(start, { x: 280, y: 290, t: 1300 })).toBe("previous");
  });

  it("纵向滚动、短距离和慢拖动都不切换学生", () => {
    expect(swipeDirection(start, { x: 230, y: 420, t: 1200 })).toBeNull();
    expect(swipeDirection(start, { x: 160, y: 300, t: 1100 })).toBeNull();
    expect(swipeDirection(start, { x: 40, y: 300, t: 1900 })).toBeNull();
  });

  it("斜向滑动以更大的纵向位移为准", () => {
    expect(swipeDirection(start, { x: 120, y: 380, t: 1200 })).toBeNull();
    expect(swipeDirection(start, { x: 80, y: 330, t: 1200 })).toBe("next");
  });
});

describe("队列里的相邻作答", () => {
  it("只在当前队列范围内移动", () => {
    expect(adjacentIndex(3, 1, "next")).toBe(2);
    expect(adjacentIndex(3, 1, "previous")).toBe(0);
    expect(adjacentIndex(3, 0, "previous")).toBeNull();
    expect(adjacentIndex(3, 2, "next")).toBeNull();
    expect(adjacentIndex(3, -1, "next")).toBeNull();
    expect(adjacentIndex(0, 0, "next")).toBeNull();
  });
});
