import { describe, expect, it } from "vitest";
import { plainStemSummary } from "../src/live/ai-import/stem-preview";

describe("AI 导题题干摘要", () => {
  it("去掉题干里的 HTML 标签，只留下五年级科学正文", () => {
    expect(plainStemSummary("<p>观察蚕豆种子的外形，首先应该记录什么？</p>")).toBe("观察蚕豆种子的外形，首先应该记录什么？");
    expect(plainStemSummary("<p>IP 首部中的 TTL 字段表示什么？</p>")).toBe("IP 首部中的 TTL 字段表示什么？");
  });

  it("重复题的原题摘要同样去掉标签，并保留图片标记", () => {
    expect(plainStemSummary("<p>观察下图中的实验装置，哪一项操作更合理？</p>\n[图]")).toBe("观察下图中的实验装置，哪一项操作更合理？\n[图]");
  });

  it("解码常见实体，比较符号本身保留", () => {
    expect(plainStemSummary("水温&nbsp;&gt;&nbsp;20℃ 时，种子更容易萌发。")).toBe("水温 > 20℃ 时，种子更容易萌发。");
    expect(plainStemSummary("比较 3 < 5 和 8 > 2。")).toBe("比较 3 < 5 和 8 > 2。");
  });
});
