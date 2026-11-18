import { validKnowledgeId } from "../knowledge/types";

/** Only this typed local context may send a question editor back to the catalog. */
export interface KnowledgeReturnContext {
  nodeId: string;
  tab?: "questions";
  keyword: string;
  availability: "all" | "active" | "inactive";
  questionKeyword: string;
  questionStatus: "all" | "draft" | "active" | "archived";
  questionPage: number;
}

const keys = new Set(["returnTo", "nodeId", "tab", "keyword", "availability", "questionKeyword", "questionStatus", "questionPage", "blankPage"]);
type Query = Record<string, unknown>;

export function knowledgeReturnFromQuery(query: Query): KnowledgeReturnContext | null {
  if (query.returnTo !== "knowledge" || Object.keys(query).some((key) => !keys.has(key))) return null;
  if (!validKnowledgeId(query.nodeId) || (query.tab !== undefined && query.tab !== "questions")) return null;
  const text = (key: string) => query[key] === undefined ? "" : typeof query[key] === "string" && Array.from(query[key] as string).length <= 100 ? query[key] as string : null;
  const keyword = text("keyword"), questionKeyword = text("questionKeyword");
  const availability = query.availability ?? "all", questionStatus = query.questionStatus ?? "all";
  const page = query.questionPage ?? "1";
  if (keyword === null || questionKeyword === null || !["all", "active", "inactive"].includes(availability as string) || !["all", "draft", "active", "archived"].includes(questionStatus as string)) return null;
  if (typeof page !== "string" || !/^[1-9][0-9]*$/.test(page) || !Number.isSafeInteger(Number(page)) || Number(page) > 2_147_483_647) return null;
  return { nodeId: query.nodeId.toLowerCase(), tab: "questions", keyword, availability: availability as KnowledgeReturnContext["availability"], questionKeyword, questionStatus: questionStatus as KnowledgeReturnContext["questionStatus"], questionPage: Number(page) };
}

export function knowledgeReturnLocation(context: KnowledgeReturnContext) {
  return { path: "/live/teacher/knowledge", query: { nodeId: context.nodeId, tab: "questions", keyword: context.keyword || undefined, availability: context.availability === "all" ? undefined : context.availability, questionKeyword: context.questionKeyword || undefined, questionStatus: context.questionStatus === "all" ? undefined : context.questionStatus, questionPage: context.questionPage === 1 ? undefined : String(context.questionPage) } };
}

export function knowledgeEditorQuery(context: KnowledgeReturnContext) {
  // Round-trip through the same validator before emitting a navigation query.
  const query = { ...knowledgeReturnLocation(context).query, returnTo: "knowledge" };
  const valid = knowledgeReturnFromQuery(query);
  if (!valid) throw new Error("知识点返回位置无效，请重新选择目录。");
  return { ...knowledgeReturnLocation(valid).query, returnTo: "knowledge" };
}
