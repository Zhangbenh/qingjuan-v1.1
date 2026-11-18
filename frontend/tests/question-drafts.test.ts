import { describe, expect, it } from "vitest";
import { filtersFromQuery, newQuestion, serializeDraft, validateDraftQuestion, validateQuestion } from "../src/live/questions/model";
import { itemFromQuestion } from "../src/live/papers/model";
import type { IncompleteQuestion, QuestionDetail } from "../src/live/questions/types";
const id = "00000000-0000-4000-8000-000000000001";
function draft(): IncompleteQuestion { return { content: { questionType: null, subject: "科学", stem: [], options: [], blankCount: null, referenceAnswer: null, rubric: "", knowledgePointIds: [] }, defaultScore: null }; }
describe("题库草稿与可用题目具有独立校验", () => {
  it("未知字段和0个知识点能保存为草稿，但完整校验仍拒绝", () => { const q = draft(); expect(validateDraftQuestion(q)).toBe(""); expect(validateQuestion(q)).toContain("题型"); const body = serializeDraft(q); expect(body.defaultScore).toBeNull(); expect(body.content.referenceAnswer).toBeNull(); expect(body.content.blankCount).toBeNull(); });
  it("显示和只读识别信息不被序列化成可写题目字段", () => { const q = draft(); q.content.knowledgeTags = ["兼容显示"]; q.content.knowledgeGroups = { books: [], units: [], lessons: [], points: [] }; expect(serializeDraft(q).content).not.toHaveProperty("knowledgeTags"); expect(serializeDraft(q).content).not.toHaveProperty("knowledgeGroups"); });
  it.each([0, -1, 0.001, 1000000])("草稿不是绕过分值约束的入口：%s", (score) => { const q = draft(); q.defaultScore = score; expect(validateDraftQuestion(q)).toContain("分值"); });
  it.each(["自由名称", "", "not-a-uuid"])("草稿也拒绝非法知识点：%s", (point) => { const q = draft(); q.content.knowledgePointIds = [point]; expect(validateDraftQuestion(q)).toContain("知识点"); });
  it("选项未补齐可保存，但选项编号不能重复", () => { const q = draft(); q.content.questionType = "single"; q.content.options = [{ id: "A", content: [] }]; expect(validateDraftQuestion(q)).toBe(""); q.content.options.push({ id: "A", content: [] }); expect(validateDraftQuestion(q)).toContain("选项编号"); });
  it("未确认图片不能借草稿保存，四图和安全编号规则不放宽", () => { const q = draft(); q.content.stem = [{ type: "image", mediaId: "" }]; expect(validateDraftQuestion(q)).toContain("图片验证"); q.content.stem = [{ type: "image", mediaId: id }]; expect(validateDraftQuestion(q)).toBe(""); q.content.stem[0] = { type: "image", mediaId: "file:///private" }; expect(validateDraftQuestion(q)).toContain("图片编号"); });
  it("草稿筛选刷新恢复，默认仍为可用题目", () => { expect(filtersFromQuery({ status: "draft" }).status).toBe("draft"); expect(filtersFromQuery({}).status).toBe("active"); });
  it("草稿即使内容完整也不能绕过状态进入组卷", () => { const q = newQuestion("科学"); const row: QuestionDetail = { ...q, status: "draft", id, createdBy: id, createdAt: "2026-11-12T00:00:00Z", updatedAt: "2026-11-12T00:00:00Z", allowedActions: ["read", "edit"] }; expect(() => itemFromQuestion(row, "k")).toThrow("可用"); });
});
