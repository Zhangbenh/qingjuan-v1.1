import { validKnowledgeId } from "../knowledge/types";
import type { RecognitionQuality, QualityIssue, QualityReviewInput, QualityRegion } from "./types";
const object = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);
const text = (v: unknown): v is string => typeof v === "string";
export function validQuality(value: unknown): value is RecognitionQuality | null | undefined {
  if (value === undefined || value === null) return true;
  if (!object(value) || value.version !== 1 || !validKnowledgeId(value.revision) || !["pending", "needs_review", "checked"].includes(String(value.status)) || !text(value.contentHash) || value.reviewedContentHash !== null && !text(value.reviewedContentHash) || value.reviewedAt !== null && !text(value.reviewedAt)) return false;
  if (!Array.isArray(value.issues) || value.issues.length > 60 || value.issues.some((issue) => !object(issue) || !validKnowledgeId(issue.id) || ["code", "field", "location", "message"].some((key) => !text(issue[key])) || !["blocking", "warning"].includes(String(issue.severity)) || typeof issue.requiresEdit !== "boolean" || issue.source !== undefined && !["rule", "model", "system"].includes(String(issue.source)) || !["open", "resolved", "acknowledged"].includes(String(issue.state)) || issue.regionIds !== undefined && (!Array.isArray(issue.regionIds) || issue.regionIds.some((id) => !text(id))))) return false;
  if (new Set(value.issues.map((issue) => (issue as { id: string }).id)).size !== value.issues.length) return false;
  if (!Array.isArray(value.regions) || value.regions.length > 60 || value.regions.some((region) => !object(region) || ["id", "label", "location"].some((key) => !text(region[key])) || region.field !== undefined && !text(region.field) || !["image", "text", "candidate"].includes(String(region.kind)) || region.blockIndex !== undefined && (!Number.isSafeInteger(region.blockIndex) || Number(region.blockIndex) < 0) || region.bbox !== undefined && !validRegionBox(region.bbox) || region.mediaIds !== undefined && (!Array.isArray(region.mediaIds) || region.mediaIds.some((id) => !validKnowledgeId(id))))) return false;
  if (new Set(value.regions.map((region) => (region as { id: string }).id)).size !== value.regions.length) return false;
  if (!Array.isArray(value.attempts) || value.attempts.length > 6 || value.attempts.some((attempt) => !object(attempt) || !Number.isSafeInteger(attempt.attempt) || Number(attempt.attempt) < 0 || Number(attempt.attempt) > 2 || !["review", "repair"].includes(String(attempt.stage)) || !["passed", "issues", "invalid", "unavailable"].includes(String(attempt.outcome)) || attempt.changes !== undefined && (!Array.isArray(attempt.changes) || attempt.changes.some((field) => !text(field))) || attempt.message !== undefined && !text(attempt.message))) return false;
  return true;
}
export function validRegionBox(value: unknown): value is [number, number, number, number] { return Array.isArray(value) && value.length === 4 && value.every((v) => typeof v === "number" && Number.isFinite(v) && v >= 0 && v <= 1) && value[0] < value[2] && value[1] < value[3]; }
export const qualityLabels = { pending: "待完成原图复核", needs_review: "有待处理的质量问题", checked: "检查项已处理" };
export function openQualityIssues(quality?: RecognitionQuality | null) { return quality?.issues.filter((issue) => issue.state === "open") ?? []; }
export function qualityBlocksActivation(quality?: RecognitionQuality | null) { return !quality || quality.status === "pending" || openQualityIssues(quality).some((issue) => issue.severity === "blocking"); }
export function emptyQualityReview(revision = ""): QualityReviewInput { return { expectedRevision: revision, issueIds: [], confirmSource: false, note: "" }; }
export function qualityReviewChanged(input: QualityReviewInput) { return input.issueIds.length > 0 || input.confirmSource || !!input.note.trim(); }
export function validateQualityReview(input: QualityReviewInput, quality?: RecognitionQuality | null): string {
  if (!qualityReviewChanged(input)) return "";
  if (!quality || input.expectedRevision !== quality.revision) return "核对记录基于旧质量版本，请保留输入并重新读取后核对。";
  if (!input.confirmSource && !input.issueIds.length) return "请先选择已核对的问题，或确认已对照原图核对当前题目。";
  if (!input.note.trim() || input.note.length > 1000) return "请填写核对说明（1—1000字），记录修正或确认的内容。";
  if (input.issueIds.some((id) => quality.issues.some((issue) => issue.id === id && issue.code === 'SOURCE_REVIEW_REQUIRED'))) return "整题原图核对须使用下方整题确认复选框，并填写说明。";
  if (input.issueIds.length > 60 || new Set(input.issueIds).size !== input.issueIds.length || input.issueIds.some((id) => !quality.issues.some((issue) => issue.id === id && issue.state === "open" && !issue.requiresEdit))) return "所选核对项已变化；明确的格式错误必须修改正文，不能直接勾选通过。";
  return "";
}
export function qualityReviewCommand(input: QualityReviewInput, quality?: RecognitionQuality | null): QualityReviewInput | undefined {
  const error = validateQualityReview(input, quality); if (error) throw new Error(error);
  return qualityReviewChanged(input) ? { ...input, issueIds: [...input.issueIds], note: input.note.trim() } : undefined;
}
export function qualityField(field: string): string { return field.replace(/^\/?content[/.]/, "").replaceAll("/", "."); }
export function qualityEditingField(issue: QualityIssue): string { const field = qualityField(issue.field); if (!field.startsWith('recognition.')) return field; return issue.location === 'stem' ? 'stem' : issue.location.startsWith('option:') ? issue.location.replace('option:', 'options.') : 'content'; }
export function fieldMatches(selected: string | undefined, field: string): boolean { if (!selected) return false; const normalized = qualityField(selected); return normalized === field || normalized.startsWith(field + "."); }
export function issueRegions(issue: QualityIssue, regions: QualityRegion[]) {
  if (issue.regionIds?.length) return regions.filter((region) => issue.regionIds!.includes(region.id));
  const field = qualityField(issue.field), block = field.match(/^(stem|options\.[^.]+\.content)\.(\d+)/);
  const index = block ? Number(block[2]) : undefined;
  return regions.filter((region) => region.location === issue.location && (index === undefined || region.blockIndex === index));
}
export function showImageCaption(value?: string): boolean { return !!value && !/^(?:题干配图|题目配图|选项[A-Za-z0-9_-]+配图)$/.test(value.trim()); }
