import { describe, expect, it } from "vitest";
import { knowledgeEditorQuery, knowledgeReturnFromQuery, knowledgeReturnLocation, type KnowledgeReturnContext } from "../src/live/questions/knowledge-return";

const context: KnowledgeReturnContext = { nodeId: "dd5ab3e3-f6c5-4c11-967a-7f1b07716752", keyword: "微小世界", availability: "inactive", questionKeyword: "食品", questionStatus: "archived", questionPage: 3 };

describe("题目编辑器的固定目录返回上下文", () => {
  it("完整恢复选中节点、目录及题目筛选和分页，且只构造固定本地路径", () => {
    const parsed = knowledgeReturnFromQuery(knowledgeEditorQuery(context));
    expect(parsed).toEqual({ ...context, tab: "questions" });
    expect(knowledgeReturnLocation(parsed!).path).toBe("/live/teacher/knowledge");
    expect(knowledgeReturnLocation(parsed!).query).toMatchObject({ nodeId: context.nodeId, tab: "questions", questionPage: "3", availability: "inactive", questionStatus: "archived" });
  });

  it("省略默认值和题目空位分页不丢失目录返回位置", () => {
    const query = knowledgeEditorQuery({ ...context, keyword: "", availability: "all", questionKeyword: "", questionStatus: "all", questionPage: 1 });
    expect(knowledgeReturnFromQuery({ ...query, blankPage: "2" })).toMatchObject({ questionPage: 1, availability: "all", questionStatus: "all", keyword: "", questionKeyword: "" });
    expect(query).not.toHaveProperty("blankPage");
  });

  it.each([
    { returnTo: "https://example.com", nodeId: context.nodeId },
    { ...knowledgeEditorQuery(context), redirect: "https://example.com" },
    { ...knowledgeEditorQuery(context), nodeId: "../questions" },
    { ...knowledgeEditorQuery(context), nodeId: [context.nodeId, context.nodeId] },
    { ...knowledgeEditorQuery(context), questionPage: "0" },
    { ...knowledgeEditorQuery(context), questionPage: "1.5" },
    { ...knowledgeEditorQuery(context), questionPage: "9007199254740992" },
    { ...knowledgeEditorQuery(context), questionPage: "2147483648" },
    { ...knowledgeEditorQuery(context), availability: "all-other" },
    { ...knowledgeEditorQuery(context), questionStatus: ["active", "archived"] },
    { ...knowledgeEditorQuery(context), keyword: "字".repeat(101) },
    { ...knowledgeEditorQuery(context), tab: "info" },
  ])("拒绝无效、额外或可用于外部跳转的查询参数", (query) => {
    expect(knowledgeReturnFromQuery(query)).toBeNull();
  });

  it("普通题库编辑查询不被识别成目录返回", () => {
    expect(knowledgeReturnFromQuery({ keyword: "原题库", page: "2", status: "active" })).toBeNull();
    expect(() => knowledgeEditorQuery({ ...context, nodeId: "bad" })).toThrow();
  });
  it("有效大写UUID规范为服务端使用的小写，恢复目录高亮", () => {
    expect(knowledgeReturnFromQuery({ ...knowledgeEditorQuery(context), nodeId: context.nodeId.toUpperCase() })?.nodeId).toBe(context.nodeId);
  });
});
