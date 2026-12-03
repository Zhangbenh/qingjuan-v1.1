import type { QuestionDetail } from "../questions/types";
import { hasPrefillableSuggestions, type ImportJobItem, type MatchingReview } from "./types";
import { allBlocks, imageKey } from "../questions/model";
import type { IncompleteQuestion, ImageChoice } from "../questions/types";

export const sameReviewPoints = (left: readonly string[], right: readonly string[]) => left.length === right.length && [...left].sort().every((id, index) => id === [...right].sort()[index]);
export function reviewItemFingerprint(item: ImportJobItem) {
  return JSON.stringify([item.questionId, item.questionStatus, item.status, item.runId, item.basedOnUpdatedAt, item.suggestions, item.warnings, item.error]);
}
export function freshReviewSuggestions(question: QuestionDetail | null, item: ImportJobItem): boolean {
  const context = question?.importMatching;
  return !!question && question.status === "draft" && !!context && context.status === "matched" && item.status === "matched" && !!context.runId && context.runId === item.runId && !!context.basedOnUpdatedAt && context.basedOnUpdatedAt === item.basedOnUpdatedAt && context.basedOnUpdatedAt === question.updatedAt && !context.stale;
}
export function autoFillReviewSuggestions(question: QuestionDetail, item: ImportJobItem): boolean {
  const context = question.importMatching;
  return !!context && freshReviewSuggestions(question, item) && hasPrefillableSuggestions(context) && hasPrefillableSuggestions(item)
    && reviewImageCount(question) === 0
    && sameReviewPoints(context.suggestions.map((suggestion) => suggestion.knowledgePointId), item.suggestions.map((suggestion) => suggestion.knowledgePointId));
}
export function reviewSelectionStale(question: QuestionDetail | null, item: ImportJobItem, review: MatchingReview | null) {
  if (!question?.importMatching || question.status !== "draft") return false;
  if (review) return !freshReviewSuggestions(question, item) || question.importMatching.runId !== review.runId || question.updatedAt !== review.basedOnUpdatedAt;
  return !!question.importMatching.suggestions.length && !freshReviewSuggestions(question, item);
}
export function reviewStemText(question: QuestionDetail | null) { return question?.content.stem.filter((block) => block.type === "text").map((block) => block.text).join("\n") || (question ? "图片题干" : "正在读取题目…"); }
export function reviewAnswerText(question: QuestionDetail | null) {
  if (!question) return "—";
  const { questionType: kind, referenceAnswer: answer } = question.content;
  if (answer === null) return "待填写";
  if (kind === "judge") return answer === "true" ? "正确" : "错误";
  if (Array.isArray(answer)) return kind === "blank" ? answer.map((value, index) => `${index + 1}. ${value || '（留空）'}`).join("；") : answer.join("、");
  return answer || "（留空）";
}
export function reviewImageCount(question: QuestionDetail | null) {
  if (!question) return 0;
  return new Set([...question.content.stem, ...question.content.options.flatMap((option) => option.content)].filter((block) => block.type === "image").map((block) => block.mediaId)).size;
}
export function reviewChoices(question: IncompleteQuestion | null): ImageChoice[] {
  if (!question) return [];
  const images = new Map(allBlocks(question).filter((block) => block.type === "image").map((block) => [imageKey(block), block]));
  return [...images].filter(([key]) => key).map(([key, block], index) => ({ key, block, label: `图片${index + 1}${block.type === "image" && block.alt ? ` · ${block.alt}` : ""}` }));
}
export function reviewBlankIndices(question: IncompleteQuestion | null, page: number): number[] {
  return Array.from({ length: Math.min(20, Math.max(0, (question?.content.blankCount ?? 0) - (page - 1) * 20)) }, (_, index) => (page - 1) * 20 + index);
}
