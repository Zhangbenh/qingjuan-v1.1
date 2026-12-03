export type ImportJobStatus = "queued" | "running" | "completed" | "partially_failed" | "failed";
export type ImportItemStatus = "queued" | "running" | "matched" | "failed" | "discarded" | "confirmed";
export interface MatchingSuggestion { knowledgePointId: string; path: string[]; reason: string; evidence: string; autoFillEligible?: boolean }
export interface MatchingError { code: string; message: string }
export interface ImportMatchingContext {
  jobId: string; importKey: string; sourceNumber: string | null; bookId: string;
  runId: string | null; basedOnUpdatedAt: string | null; status: ImportItemStatus;
  suggestions: MatchingSuggestion[]; warnings: string[]; error: MatchingError | null;
  stale: boolean; matchingAvailable: boolean;
}
export interface ImportJobSummary {
  id: string; packageId: string; bookId: string;
  book: { id: string; name: string; subject: string; gradeLevel: number; volume: string };
  status: ImportJobStatus; runId: string | null; runKind: string | null;
  questionCount: number; mediaCount: number; matchedCount: number; failedCount: number;
  draftCount: number; activeCount: number; discardedCount: number;
  createdAt: string; updatedAt: string; error: MatchingError | null; matchingAvailable: boolean;
}
export interface ImportJobItem {
  id: string; importKey: string; sourceNumber: string | null; questionId: string | null;
  questionStatus: "draft" | "active" | "archived" | null; status: ImportItemStatus;
  runId: string | null; basedOnUpdatedAt: string | null; suggestions: MatchingSuggestion[];
  warnings: string[]; error: MatchingError | null; usage: Record<string, unknown>; attemptCount: number;
}
export interface ImportJob extends ImportJobSummary { items: ImportJobItem[]; model: string; promptVersion: string }
export interface ImportJobPage { items: ImportJobSummary[]; page: number; pageSize: number; total: number }
export interface ImportJobCreated { job: ImportJob; replayed: boolean; createdQuestionCount: number; createdMediaCount: number }
export interface ImportJobRun { job: ImportJob; replayed: boolean; acceptedRunId: string }
export interface MatchingReview { runId: string; basedOnUpdatedAt: string }
export const importJobLabels: Record<ImportJobStatus, string> = { queued: "等待匹配", running: "匹配中", completed: "匹配完成", partially_failed: "部分匹配失败", failed: "匹配失败" };
export function importQuestionState(item: Pick<ImportJobItem, "questionStatus" | "status">): string {
  if (item.questionStatus === "active") return "已确认为可用";
  if (item.questionStatus === "archived") return "已归档";
  return item.status === "discarded" || item.questionStatus === null ? "草稿已删除" : "待校对草稿";
}
export const importMatchingLabels: Record<ImportItemStatus, string> = { queued: "等待匹配", running: "匹配中", matched: "已完成匹配", failed: "匹配失败", discarded: "不再匹配", confirmed: "人工确认，跳过匹配" };
type ImportMatchingStatus = ImportJobStatus | ImportItemStatus;
type ImportJobProgress = Pick<ImportJobSummary, "status" | "matchingAvailable" | "error">;
const matchingStatusLabels = { ...importJobLabels, ...importMatchingLabels };
export const importMatchingPending = (status: ImportMatchingStatus): boolean => status === "queued" || status === "running";
export function hasPrefillableSuggestions(matching: Pick<ImportMatchingContext, "status" | "suggestions" | "warnings">): boolean {
  return matching.status === "matched" && matching.warnings.length === 0 && matching.suggestions.length > 0
    && matching.suggestions.every((suggestion) => suggestion.autoFillEligible === true);
}
export const importJobPending = (job: Pick<ImportJobSummary, "status">): boolean => importMatchingPending(job.status);
export const importJobShouldPoll = (job: Pick<ImportJobSummary, "status" | "matchingAvailable">): boolean => job.matchingAvailable && importJobPending(job);
export const importJobWaitingForProvider = (job: ImportJobProgress): boolean => importJobShouldPoll(job) && job.error?.code === "MATCHING_PROVIDER_COOLDOWN";
export const importMatchingPaused = (status: ImportMatchingStatus, matchingAvailable: boolean): boolean => !matchingAvailable && importMatchingPending(status);
export function importMatchingStatusLabel(status: ImportMatchingStatus, matchingAvailable: boolean): string {
  return importMatchingPaused(status, matchingAvailable) ? "匹配暂停" : matchingStatusLabels[status];
}
export function importJobStatusLabel(job: ImportJobProgress): string {
  return importJobWaitingForProvider(job) ? "等待 AI 恢复" : importMatchingStatusLabel(job.status, job.matchingAvailable);
}
