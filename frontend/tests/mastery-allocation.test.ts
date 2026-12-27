import { describe, expect, it } from "vitest";
import { classifyMastery, distributeBucket, formatMasteryRate, masteryScopePoints, scaleBuckets, shortageNotice, suggestedPointCount } from "../src/live/papers/mastery-allocation";

describe("按掌握情况分配题量", () => {
  it("按得分率和是否只考过一题划分薄弱、巩固、未考和掌握较好", () => {
    expect(classifyMastery(null, 0)).toBe("untested");
    expect(classifyMastery(100, 1)).toBe("weak");
    expect(classifyMastery(79.99, 3)).toBe("weak");
    expect(classifyMastery(80, 3)).toBe("consolidate");
    expect(classifyMastery(90, 4)).toBe("consolidate");
    expect(classifyMastery(90.01, 4)).toBe("strong");
    expect(suggestedPointCount("weak", 5)).toBe(2);
    expect(suggestedPointCount("weak", 1)).toBe(1);
    expect(suggestedPointCount("consolidate", 4)).toBe(1);
    expect(suggestedPointCount("untested", 3)).toBe(1);
    expect(suggestedPointCount("strong", 8)).toBe(0);
    expect(formatMasteryRate({ scoreRate: null, testedQuestionCount: 0, band: "untested" })).toBe("未考过");
    expect(formatMasteryRate({ scoreRate: 62.5, testedQuestionCount: 3, band: "weak" })).toBe("得分率 62.5%");
    expect(masteryScopePoints(["weak", "strong", "empty"], { weak: "weak", strong: "strong", empty: "untested" }, { weak: 3, strong: 4, empty: 0 })).toEqual(["weak"]);
  });

  it("薄弱部分得分率越低分到的题越多，题不够时只报告缺口", () => {
    const result = distributeBucket([
      { pointId: "low", cap: 5, weight: 40 },
      { pointId: "high", cap: 5, weight: 10 },
    ], 6);
    expect(result.shortage).toBe(0);
    expect(result.counts.low).toBeGreaterThan(result.counts.high!);
    expect(result.assigned).toBe(6);
    const short = distributeBucket([
      { pointId: "only", cap: 2, weight: 1 },
    ], 5);
    expect(short.assigned).toBe(2);
    expect(short.shortage).toBe(3);
    expect(shortageNotice("weak", 5, 2)).toContain("还缺3题");
    expect(shortageNotice("weak", 5, 2)).toContain("没有从其他部分补题");
  });

  it("改题目总数时按三部分原有比例拆开", () => {
    expect(scaleBuckets({ weak: 4, consolidate: 2, untested: 2 }, 12)).toEqual({ weak: 6, consolidate: 3, untested: 3 });
    expect(scaleBuckets({ weak: 0, consolidate: 0, untested: 0 }, 5)).toEqual({ weak: 2, consolidate: 2, untested: 1 });
  });
});
