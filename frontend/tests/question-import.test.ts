import { describe, expect, it } from "vitest";
import { MAX_IMPORT_BYTES, validateImportFile } from "../src/live/questions/import-types";

describe("题库批量导入边界", () => {
  it("选择阶段只检查ZIP外观和大小，内容校验留给服务器", () => {
    expect(validateImportFile(new File(["not unzipped here"], "questions.ZIP"))).toBe("");
    expect(validateImportFile(new File(["text"], "questions.docx"))).toContain("标准ZIP");
    expect(validateImportFile(new File([], "empty.zip"))).toContain("为空");
    expect(validateImportFile({ name: "too-large.zip", size: MAX_IMPORT_BYTES + 1 } as File)).toContain("50MiB");
  });
});
