import { describe, expect, it } from "vitest";
import { classifyMastery, countsAreFeasible, distributeBucket, formatMasteryRate, masteryBucketHint, masteryScopePoints, reduceCountsForOverlap, scaleBuckets, shortageNotice, suggestedPointCount } from "../src/live/papers/mastery-allocation";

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

  it("说明写出知识点数量、建议题量和暂无可用题，改题量后改写当前分配", () => {
    expect(masteryBucketHint("weak", [
      ...Array.from({ length: 50 }, () => ({ usableCount: 3, allocated: 2 })),
      ...Array.from({ length: 6 }, () => ({ usableCount: 1, allocated: 1 })),
      { usableCount: 0, allocated: 0 },
    ], "suggested")).toBe("薄弱：57 个知识点，每个建议 2 题。其中 6 个只有 1 道可用题，1 个暂无可用题。");
    expect(masteryBucketHint("consolidate", Array.from({ length: 11 }, () => ({ usableCount: 2, allocated: 1 })), "suggested")).toBe("巩固：11 个知识点，每个建议 1 题。");
    expect(masteryBucketHint("untested", [
      ...Array.from({ length: 34 }, () => ({ usableCount: 2, allocated: 1 })),
      ...Array.from({ length: 26 }, () => ({ usableCount: 0, allocated: 0 })),
    ], "suggested")).toBe("还没考过：60 个知识点，每个建议 1 题。其中 26 个暂无可用题。");
    expect(masteryBucketHint("weak", [
      { usableCount: 3, allocated: 1 },
      { usableCount: 0, allocated: 0 },
    ], "allocated")).toBe("薄弱：2 个知识点，1 个分到 1 题，1 个分到 0 题。其中 1 个暂无可用题。");
  });

  it("两个知识点共用唯一题目时，打开建议会减到可以抽出的题数", () => {
    const pools = { left: ["shared"], right: ["shared"], other: ["own"] };
    expect(countsAreFeasible(pools, { left: 1, right: 1, other: 1 })).toBe(false);
    const reduced = reduceCountsForOverlap({ left: 1, right: 1, other: 1 }, pools, (a, b) => b.localeCompare(a));
    expect(reduced.other).toBe(1);
    expect((reduced.left ?? 0) + (reduced.right ?? 0)).toBe(1);
    expect(countsAreFeasible(pools, reduced)).toBe(true);
    expect(Object.values(reduced).reduce((sum, count) => sum + count, 0)).toBe(2);
  });
});
