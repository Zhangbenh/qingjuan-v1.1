import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { BATCH_DRAWER_SIZE, batchSummaryColumns } from "../src/live/ai-import/drawer-layout";

const page = readFileSync(new URL("../src/live/ai-import/AiImportPage.vue", import.meta.url), "utf8");

describe("AI 导题批次详情抽屉布局", () => {
  it("抽屉宽度取 78% 与 1100px 的较小值，并且不超过视口", () => {
    expect(BATCH_DRAWER_SIZE).toBe("min(78%, 1100px, 100%)");
    expect(page).toContain(':size="BATCH_DRAWER_SIZE"');
    expect(page).toContain("max-width: 100%");
  });

  it("摘要列数随视口减少，题目表固定编号、状态和操作列", () => {
    expect(batchSummaryColumns(390)).toBe(1);
    expect(batchSummaryColumns(1024)).toBe(2);
    expect(batchSummaryColumns(1440)).toBe(3);
    expect(batchSummaryColumns(1920)).toBe(3);
    expect(page).toContain(':column="summaryColumns"');
    expect(page).toContain('label="题目编号" width="112"');
    expect(page).toContain('label="状态" width="108"');
    expect(page).toContain('label="题干摘要" min-width="160"');
    expect(page).toContain('label="操作" width="96"');
    expect(page).toContain('table-layout="fixed"');
  });

  it("状态标签沿用草稿、已确认和跳过重复的类型，并提高文字对比", () => {
    expect(page).toContain('if (status === "confirmed") return "success"');
    expect(page).toContain('if (status === "draft" || status === "needs_reseal") return "warning"');
    expect(page).toContain('if (status === "sealed") return "primary"');
    expect(page).toContain('class="ai-status-tag"');
    expect(page).toContain("--el-tag-text-color: #8a4b08");
  });

  it("待重新封批使用橙色提醒标签，并在详情抽屉提示清单失效", () => {
    expect(page).toContain('needs_reseal: "待重新封批"');
    expect(page).toContain('label="状态" width="128"');
    expect(page).toContain("detail.status === 'needs_reseal'");
    expect(page).toContain("清单已失效，请让 AI 重新封批。");
  });
});
