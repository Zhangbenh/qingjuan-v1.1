import type { LocationQuery } from "vue-router";
import { LiveApiError } from "../http";
import { clone, serialize, validateQuestion, validateScoreText } from "../questions/model";
import type { MediaAsset, QuestionDetail } from "../questions/types";
import { subjectWriteError } from "../subjects";
import { parseGradeChoice } from "../taught-scope";
import { paperStatusLabels, type PaperBody, type PaperDetail, type PaperDraft, type DraftPaperItem, type PaperFilters, type PaperSaveResult } from "./types";
export const validId = (value: unknown): value is string => typeof value === "string" && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(value);
const positive = (value: unknown, fallback: number, max = Number.MAX_SAFE_INTEGER) => typeof value === "string" && /^[1-9][0-9]*$/.test(value) && Number.isSafeInteger(Number(value)) && Number(value) <= max ? Number(value) : fallback;
const text = (value: unknown) => typeof value === "string" ? value : "";
export function paperFilters(query: LocationQuery): PaperFilters {
  const status = text(query.status);
  return { page: positive(query.page, 1), pageSize: positive(query.pageSize, 20, 100), keyword: text(query.keyword).slice(0, 100), status: status in paperStatusLabels ? status as PaperFilters["status"] : "all", owner: query.owner === "mine" ? "mine" : "all", ...(text(query.subject).trim() ? { subject: text(query.subject).trim().slice(0, 64) } : {}), ...parseGradeChoice(query) };
}
export function paperQuery(filters: PaperFilters) { return Object.fromEntries(Object.entries(filters).filter(([, value]) => value !== undefined && value !== "").map(([key, value]) => [key, String(value)])); }
export function newPaper(): PaperDraft { return { title: "", subject: "", description: "", gradeLevel: null, items: [] }; }
export function itemFromQuestion(record: QuestionDetail, key: string): DraftPaperItem {
  if (record.status !== "active") throw new Error("只有已确认的可用题目可以加入试卷。");
  return { key, paperItemId: null, sourceQuestionId: record.id, question: clone({ content: record.content, defaultScore: record.defaultScore }), scoreInput: String(record.defaultScore), legacyKnowledge: false };
}
export function draftFromPaper(record: PaperDetail, keyById: Map<string, string> = new Map()): PaperDraft {
  return {
    title: record.title, subject: record.subject, description: record.description, gradeLevel: record.gradeLevel ?? null,
    items: record.items.map((item) => ({
      key: keyById.get(item.paperItemId) ?? item.paperItemId,
      paperItemId: item.paperItemId,
      sourceQuestionId: item.sourceQuestionId,
      question: clone({ content: item.content, defaultScore: item.score }),
      scoreInput: String(item.score),
      legacyKnowledge: item.content.knowledgePointIds.length === 0,
      explanation: item.explanation,
      ...(item.explanationFromQuestion ? { explanationFromQuestion: true } : {}),
    })),
  };
}
/** Sum integer cents rather than binary fractions; the paper total has no per-item maximum. */
export function paperTotal(draft: PaperDraft): number | null {
  if (draft.items.some((item) => validateScoreText(item.scoreInput))) return null;
  return draft.items.reduce((sum, item) => sum + Math.round(Number(item.scoreInput) * 100), 0) / 100;
}
export function serializePaper(draft: PaperDraft): PaperBody {
  return {
    title: draft.title.trim(), subject: draft.subject.trim(), description: draft.description, gradeLevel: draft.gradeLevel ?? null,
    items: draft.items.map((item, index) => {
      const score = Number(item.scoreInput);
      const content = serialize({ content: item.question.content, defaultScore: score }).content;
      delete content.explanation;
      const questionOwnsExplanation = Boolean(item.explanationFromQuestion || item.question.content.explanation?.trim());
      return {
        ...(item.paperItemId ? { paperItemId: item.paperItemId } : { paperItemId: null, clientItemKey: item.key }),
        sourceQuestionId: item.sourceQuestionId, order: index + 1, score,
        content,
        ...(questionOwnsExplanation || item.explanation === undefined ? {} : { explanation: item.explanation }),
      };
    }),
  };
}
export function validatePaperItemExplanation(value: unknown): string {
  if (value === undefined) return "";
  if (typeof value !== "string") return "解题解析须为文字。";
  return Array.from(value).length > 10000 ? "解题解析不能超过10000个字符。" : "";
}
export function validatePaper(draft: PaperDraft, assets: Record<string, MediaAsset> = {}, allowPending = false, token?: string): string {
  const len = (value: string) => Array.from(value).length;
  if (!draft.title.trim() || len(draft.title.trim()) > 200) return "试卷名称须为1–200个字符。";
  const subjectError = subjectWriteError(draft.subject); if (subjectError) return subjectError;
  if (len(draft.description) > 10000) return "试卷说明不能超过10000个字符。";
  if (draft.items.length > 999) return "整卷最多999题。";
  if (new Set(draft.items.map((item) => item.key)).size !== draft.items.length || new Set(draft.items.filter((item) => item.paperItemId).map((item) => item.paperItemId)).size !== draft.items.filter((item) => item.paperItemId).length) return "卷内题目标识重复，请重新读取核对。";
  for (const [index, item] of draft.items.entries()) {
    const prefix = `第${index + 1}题：`;
    if (!item.key || item.key.length > 80 || item.paperItemId !== null && !validId(item.paperItemId) || item.sourceQuestionId !== null && !validId(item.sourceQuestionId)) return prefix + "题目标识无效。";
    if (item.question.content.subject !== draft.subject.trim()) return prefix + "题目学科与试卷不一致，请重新选题。";
    const scoreError = validateScoreText(item.scoreInput); if (scoreError) return prefix + scoreError.replace("默认分值", "本卷分值");
    const explanationError = validatePaperItemExplanation(item.explanation); if (explanationError) return prefix + explanationError;
    const value = clone(item.question); value.defaultScore = Number(item.scoreInput);
    const failure = validateQuestion(value, assets, allowPending, Boolean(item.paperItemId) && item.legacyKnowledge && !item.question.content.knowledgePointIds.length); if (failure) return prefix + failure;
  }
  // Reserve missing UUID bytes for not-yet-uploaded files, then check the exact final body again.
  const body = JSON.stringify({ ...serializePaper(draft), ...(token ? { expectedUpdatedAt: token } : {}) }).replace(/"mediaId":""/g, '"mediaId":"00000000-0000-4000-8000-000000000000"');
  if (new TextEncoder().encode(body).length > 2 * 1024 * 1024) return "整卷内容超过2MiB，请减少文字或题目数量。";
  return "";
}
const invalid = (): never => { throw new LiveApiError(200, "INVALID_RESPONSE", "试卷响应不完整，请停止写入并重新读取核对。"); };
/** Validate parent and all children before accepting a new baseline or identifier mapping. */
export function assertPaperDetail(value: unknown): asserts value is PaperDetail {
  try {
    const p = value as PaperDetail;
    const time = (value: unknown) => typeof value === "string" && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(value);
    if (!p || !validId(p.id) || !validId(p.createdBy) || typeof p.title !== "string" || !p.title.trim() || Array.from(p.title).length > 200 || typeof p.subject !== "string" || !p.subject.trim() || Array.from(p.subject).length > 64 || typeof p.description !== "string" || Array.from(p.description).length > 10000 || !(p.gradeLevel == null || (Number.isInteger(p.gradeLevel) && p.gradeLevel >= 1 && p.gradeLevel <= 12)) || !(p.status in paperStatusLabels) || !time(p.updatedAt) || !time(p.createdAt) || !Array.isArray(p.items) || p.items.length > 999 || p.questionCount !== p.items.length || !Array.isArray(p.allowedActions) || p.allowedActions.some((a) => !["read", "edit", "copy", "archive", "delete"].includes(a)) || new Set(p.items.map((i) => i.paperItemId)).size !== p.items.length) invalid();
    p.items.forEach((item, index) => {
      if (!validId(item.paperItemId) || item.sourceQuestionId !== null && !validId(item.sourceQuestionId) || item.order !== index + 1 || item.content.subject !== p.subject || validatePaperItemExplanation(item.explanation) || validateQuestion({ content: item.content, defaultScore: item.score }, {}, false, !item.content.knowledgePointIds.length)) invalid();
    });
    if (!Number.isFinite(p.fullScore) || p.fullScore < 0 || Math.round(p.fullScore * 100) !== p.items.reduce((sum, i) => sum + Math.round(i.score * 100), 0) || Number(p.fullScore.toFixed(2)) !== p.fullScore) invalid();
  } catch { invalid(); }
}
export function assertPaperSave(value: unknown, request: PaperBody, expectedId?: string): asserts value is PaperSaveResult {
  const result = value as PaperSaveResult; assertPaperDetail(result?.paper);
  if (expectedId && result.paper.id !== expectedId || result.paper.status !== "draft" || !Array.isArray(result.itemIdMap) || result.paper.items.length !== request.items.length || result.paper.title !== request.title || result.paper.subject !== request.subject || result.paper.description !== request.description || (request.gradeLevel ?? null) !== (result.paper.gradeLevel ?? null)) invalid();
  const fresh = request.items.filter((item) => item.paperItemId === null);
  if (result.itemIdMap.length !== fresh.length || new Set(result.itemIdMap.map((m) => m.clientItemKey)).size !== fresh.length || new Set(result.itemIdMap.map((m) => m.paperItemId)).size !== fresh.length) invalid();
  request.items.forEach((input, index) => {
    const output = result.paper.items[index]!;
    const mapped = input.paperItemId === null ? result.itemIdMap.find((m) => m.clientItemKey === input.clientItemKey)?.paperItemId : input.paperItemId;
    if (!mapped || output.paperItemId !== mapped || output.sourceQuestionId !== input.sourceQuestionId || output.score !== input.score
      || input.explanation !== undefined && (output.explanation ?? "") !== input.explanation
      || normalizedContent(output.content) !== normalizedContent(input.content)) invalid();
  });
}
function normalizedContent(value: unknown): string {
  function normalize(input: unknown): unknown {
    if (Array.isArray(input)) return input.map(normalize);
    if (input && typeof input === "object") {
      const object = input as Record<string, unknown>;
      const keys = new Set(Object.keys(object).filter((key) => !["knowledgeTags", "knowledgeGroups"].includes(key))); if (object.type === "image") keys.add("alt");
      return Object.fromEntries([...keys].sort().map((key) => [key, normalize(key === "knowledgePointIds" && Array.isArray(object[key]) ? [...object[key] as string[]].sort() : object.type === "image" && key === "alt" ? object.alt ?? "" : object[key])]));
    }
    return input;
  }
  return JSON.stringify(normalize(value));
}
