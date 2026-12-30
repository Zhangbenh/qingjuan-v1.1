import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { formatAiImportTime } from "../src/live/ai-import/time";

const page = readFileSync(new URL("../src/live/ai-import/AiImportPage.vue", import.meta.url), "utf8");

describe("AI 导题时间显示", () => {
  it("把带时区的 UTC 时间显示成北京时间，精确到分钟", () => {
    expect(formatAiImportTime("2026-12-30T16:57:57.982948Z")).toBe("2026-12-31 00:57");
    expect(formatAiImportTime("2026-12-30T16:52:25.323630+00:00")).toBe("2026-12-31 00:52");
    expect(formatAiImportTime(null)).toBe("—");
  });

  it("批次列表、抽屉和密钥列表都使用同一时间格式", () => {
    expect(page).toContain("formatAiImportTime");
    expect(page).toContain("when(row.lastUsedAt)");
    expect(page).toContain("when(row.createdAt)");
    expect(page).toContain("when(row.revokedAt)");
    expect(page).toContain("when(detail.createdAt)");
    expect(page).toContain("when(detail.sealedAt)");
    expect(page).toContain("when(detail.confirmedAt)");
    expect(page).not.toContain('replace("T", " ")');
  });
});
