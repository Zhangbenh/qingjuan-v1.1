import { describe, expect, it } from "vitest";
import { queueProgress } from "../src/live/grading/grading-progress";

describe("阅卷进度文案", () => {
  it("用当前队列位置和总份数", () => {
    expect(queueProgress(0, 2)).toBe("第 1/2 份");
    expect(queueProgress(1, 2)).toBe("第 2/2 份");
  });

  it("当前作答不在已加载队列时只报告总数", () => {
    expect(queueProgress(-1, 2)).toBe("当前队列外 · 共 2 份");
    expect(queueProgress(3, 2)).toBe("当前队列外 · 共 2 份");
  });

  it("没有队列时不显示进度", () => {
    expect(queueProgress(0, 0)).toBe("");
  });
});
