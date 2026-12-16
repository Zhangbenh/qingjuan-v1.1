import { emptyKnowledgeGroups, validKnowledgeId } from "../knowledge/types";
import { DEFAULT_SUBJECT, subjectWriteError } from "../subjects";
import type { LocationQuery } from "vue-router";
export { mayHaveWritten } from "../http";
import { questionLabels, type DraftQuestion, type QuestionBody, type DraftBlock, type QuestionFilters, type QuestionType, type MediaAsset, type IncompleteQuestion, type DraftQuestionBody } from "./types";
export const clone = <T>(value: T): T => JSON.parse(JSON.stringify(value));
export function newQuestion(subject = DEFAULT_SUBJECT): DraftQuestion {
  return { content: { questionType: "single", subject, stem: [{ type: "text", text: "" }], options: ["A", "B", "C", "D"].map((id) => ({ id, content: [{ type: "text" as const, text: "" }] })), blankCount: 0, referenceAnswer: "", rubric: "", explanation: "", knowledgePointIds: [], knowledgeGroups: emptyKnowledgeGroups(), knowledgeTags: [] }, defaultScore: 5 };
}
function positive(value: unknown, fallback: number, max = Number.MAX_SAFE_INTEGER) { return typeof value === "string" && /^[1-9][0-9]*$/.test(value) && Number.isSafeInteger(Number(value)) && Number(value) <= max ? Number(value) : fallback; }
const text = (value: unknown) => typeof value === "string" ? value : "";
export function filtersFromQuery(query: LocationQuery): QuestionFilters {
  const type = text(query.questionType), status = text(query.status);
  return { page: positive(query.page, 1), pageSize: positive(query.pageSize, 20, 100), keyword: text(query.keyword).slice(0, 100), status: status === "draft" || status === "archived" || status === "all" ? status : "active", ...(type in questionLabels ? { questionType: type as QuestionType } : {}), ...(text(query.subject).trim() ? { subject: text(query.subject).trim().slice(0, 64) } : {}), ...((Array.isArray(query.knowledgeNodeIds) ? query.knowledgeNodeIds : text(query.knowledgeNodeIds).split(",")).some(validKnowledgeId) ? { knowledgeNodeIds: [...new Set((Array.isArray(query.knowledgeNodeIds) ? query.knowledgeNodeIds : text(query.knowledgeNodeIds).split(",")).filter(validKnowledgeId))].slice(0, 20), knowledgeMatch: query.knowledgeMatch === "all" ? "all" as const : "any" as const } : {}) };
}
export function filterQuery(filters: QuestionFilters) { return Object.fromEntries(Object.entries(filters).filter(([, value]) => value !== undefined && value !== "").map(([key, value]) => [key, Array.isArray(value) ? value.join(",") : String(value)])); }
export function allBlocks(draft: IncompleteQuestion): DraftBlock[] { return [...draft.content.stem, ...draft.content.options.flatMap((x) => x.content)]; }
export function imageKey(block: DraftBlock) { return block.type === "image" ? block.mediaId || ("assetKey" in block ? block.assetKey : "") : ""; }
export function imageCount(draft: IncompleteQuestion) { return new Set(allBlocks(draft).filter((b) => b.type === "image").map(imageKey).filter(Boolean)).size; }
export function serialize(draft: DraftQuestion): QuestionBody {
  const blocks = (items: DraftBlock[]) => items.map((b) => b.type === "text" ? { type: "text" as const, text: b.text } : { type: "image" as const, mediaId: b.mediaId, ...(b.alt ? { alt: b.alt } : {}) });
  const { knowledgeTags: _tags, knowledgeGroups: _groups, ...content } = clone(draft.content);
  return { defaultScore: draft.defaultScore, content: { ...content, subject: draft.content.subject.trim(), knowledgePointIds: [...draft.content.knowledgePointIds], stem: blocks(draft.content.stem), options: draft.content.options.map((o) => ({ id: o.id, content: blocks(o.content) })) } };
}
const length = (s: string) => Array.from(s).length;
export function validateScoreText(value: string): string {
  if (!/^\d+(?:\.\d{1,2})?$/.test(value) || !Number.isFinite(Number(value)) || Number(value) <= 0 || Number(value) > 999999.99) return "默认分值须大于0、最多两位小数且不超过999999.99。";
  return "";
}
export function validateQuestion(draft: IncompleteQuestion, assets: Record<string, MediaAsset> = {}, allowPending = false, allowLegacyKnowledge = false): string {
  const c = draft.content;
  if (!c.questionType || !(c.questionType in questionLabels)) return "请选择有效题型。";
  const subjectError = subjectWriteError(c.subject); if (subjectError) return subjectError;
  if (draft.defaultScore === null || !Number.isFinite(draft.defaultScore) || draft.defaultScore <= 0 || draft.defaultScore > 999999.99 || Math.abs(draft.defaultScore * 100 - Math.round(draft.defaultScore * 100)) > 0.000001) return "默认分值须大于0、最多两位小数且不超过999999.99。";
  if (!Array.isArray(c.knowledgePointIds) || (!allowLegacyKnowledge && c.knowledgePointIds.length < 1) || c.knowledgePointIds.length > 20 || c.knowledgePointIds.some((id) => !validKnowledgeId(id)) || new Set(c.knowledgePointIds).size !== c.knowledgePointIds.length) return "请选择1—20个不重复的具体知识点。";
  if (length(c.rubric) > 10000) return "评分说明不能超过10000个字符。";
  if (length(c.explanation ?? "") > 10000) return "解题解析不能超过10000个字符。";
  if (imageCount(draft) > 4) return "题干和全部选项最多引用四张不同图片。";
  for (const blocks of [c.stem, ...c.options.map((o) => o.content)]) {
    if (blocks.length < 1 || blocks.length > 200 || !blocks.some((b) => b.type === "image" || (b.type === "text" && b.text.trim()))) return "题干和每个选项须有文字或图片，最多200个内容块。";
    for (const block of blocks) {
      if (block.type === "text" && length(block.text) > 50000) return "单个文字块不能超过50000字符。";
      if (block.type === "image") {
        if (length(block.alt ?? "") > 300) return "图片说明不能超过300字符。";
        if (block.mediaId && !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(block.mediaId)) return "图片编号无效，请重新选择图片。";
        if (!block.mediaId) {
          const asset = "assetKey" in block ? assets[block.assetKey] : undefined;
          if (!allowPending || !asset || !["ready", "uploaded"].includes(asset.status)) return asset?.error || "请等待图片验证完成，处理失败图片后再保存。";
        }
      }
    }
  }
  if (c.questionType === "single" || c.questionType === "multiple") {
    if (c.blankCount !== 0 || c.options.length < 2 || c.options.length > 20 || c.options.some((o) => !/^[A-Za-z0-9_-]{1,16}$/.test(o.id)) || new Set(c.options.map((o) => o.id)).size !== c.options.length) return "选择题须有2–20个不同编号的选项。";
    const refs = typeof c.referenceAnswer === "string" ? [c.referenceAnswer] : c.referenceAnswer;
    if (!refs || !refs.length || refs.some((id) => !c.options.some((o) => o.id === id)) || new Set(refs).size !== refs.length || (c.questionType === "single" && typeof c.referenceAnswer !== "string") || (c.questionType === "multiple" && !Array.isArray(c.referenceAnswer))) return "请选择有效且不重复的参考答案。";
  } else {
    if (c.options.length) return "判断、填空、简答题不保存选择项。";
    if (c.questionType === "blank") {
      if (c.blankCount === null || !Number.isInteger(c.blankCount) || c.blankCount < 1 || c.blankCount > 999 || !Array.isArray(c.referenceAnswer) || c.referenceAnswer.length !== c.blankCount) return "填空题须有1–999个空位，逐空参考数组长度必须一致。";
    } else if (c.blankCount !== 0 || typeof c.referenceAnswer !== "string" || (c.questionType === "judge" && !["true", "false"].includes(c.referenceAnswer))) return "请检查当前题型的参考答案和空位数。";
  }
  if (c.referenceAnswer === null || (Array.isArray(c.referenceAnswer) ? c.referenceAnswer : [c.referenceAnswer]).some((s) => length(s) > 20000)) return "单项参考答案不能超过20000字符。";
  if (new TextEncoder().encode(JSON.stringify(serializeDraft(draft))).byteLength > 2 * 1024 * 1024 - 200) return "题目内容接近或超过2MiB，请减少文字量。";
  return "";
}

/** Draft persistence preserves unknown values; complete papers keep the strict serializer. */
export function serializeDraft(draft: IncompleteQuestion): DraftQuestionBody {
  const { knowledgeTags: _tags, knowledgeGroups: _groups, ...content } = clone(draft.content);
  const blocks = (items: DraftBlock[]) => items.map((b) => b.type === "text" ? { type: "text" as const, text: b.text } : { type: "image" as const, mediaId: b.mediaId, ...(b.alt ? { alt: b.alt } : {}) });
  return { defaultScore: draft.defaultScore, content: { ...content, subject: content.subject.trim(), stem: blocks(content.stem), options: content.options.map((o) => ({ id: o.id, content: blocks(o.content) })) } };
}
export function validateDraftQuestion(draft: IncompleteQuestion, assets: Record<string, MediaAsset> = {}, allowPending = false): string {
  const c = draft.content;
  const subjectError = subjectWriteError(c.subject); if (subjectError) return subjectError;
  if (c.questionType !== null && !(c.questionType in questionLabels)) return "请选择有效题型或保留待确定。";
  if (draft.defaultScore !== null && (!Number.isFinite(draft.defaultScore) || draft.defaultScore <= 0 || draft.defaultScore > 999999.99 || Math.abs(draft.defaultScore * 100 - Math.round(draft.defaultScore * 100)) > 0.000001)) return "分值须大于0且最多两位小数；未知时留空。";
  if (c.blankCount !== null && (!Number.isInteger(c.blankCount) || c.blankCount < 0 || c.blankCount > 999)) return "空位数量须为0–999或留空。";
  if (!Array.isArray(c.knowledgePointIds) || c.knowledgePointIds.length > 20 || c.knowledgePointIds.some((id) => !validKnowledgeId(id)) || new Set(c.knowledgePointIds).size !== c.knowledgePointIds.length) return "草稿可暂不选择知识点；已有选择须为不重复的有效编号，最多20项。";
  if (length(c.rubric) > 10000 || length(c.explanation ?? "") > 10000 || imageCount(draft) > 4) return "请检查评分说明、解题解析长度及每题最多四张不同图片的限制。";
  if (c.options.length > 20 || c.options.some((o) => !/^[A-Za-z0-9_-]{1,16}$/.test(o.id)) || new Set(c.options.map((o) => o.id)).size !== c.options.length) return "选项编号须有效且不重复，最多20项。";
  for (const group of [c.stem, ...c.options.map((o) => o.content)]) {
    if (group.length > 200) return "每组最多200个图文块。";
    for (const b of group) {
      if (b.type === "text" && length(b.text) > 50000) return "单个文字块不能超过50000字符。";
      if (b.type === "image") {
        if (length(b.alt ?? "") > 300) return "图片说明不能超过300字符。";
        if (b.mediaId && !validKnowledgeId(b.mediaId)) return "图片编号无效。";
        if (!b.mediaId) { const a = "assetKey" in b ? assets[b.assetKey] : undefined; if (!allowPending || !a || !["ready", "uploaded"].includes(a.status)) return a?.error || "请完成图片验证后再保存草稿。"; }
      }
    }
  }
  if (c.referenceAnswer !== null && (Array.isArray(c.referenceAnswer) ? c.referenceAnswer : [c.referenceAnswer]).some((v) => typeof v !== "string" || length(v) > 20000)) return "请检查参考答案格式及长度。";
  if (new TextEncoder().encode(JSON.stringify(serializeDraft(draft))).byteLength > 2 * 1024 * 1024 - 200) return "草稿内容接近或超过2MiB。";
  return "";
}
