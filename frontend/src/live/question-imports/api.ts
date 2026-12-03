import { LiveApiError } from "../http";
import { useLiveSession } from "../session";
import { validKnowledgeId } from "../knowledge/types";
import type { ImportJob, ImportJobCreated, ImportJobPage, ImportJobRun, ImportJobSummary, ImportMatchingContext } from "./types";
const object = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);
const count = (v: unknown): v is number => Number.isSafeInteger(v) && Number(v) >= 0;
const nullableId = (v: unknown) => v === null || validKnowledgeId(v);
const nullableText = (v: unknown) => v === null || typeof v === "string";
function fail(): never { throw new LiveApiError(200, "INVALID_RESPONSE", "导入批次响应不完整，请重新读取核对，勿重复创建。"); }
function suggestions(v: unknown): boolean { return Array.isArray(v) && v.length <= 20 && v.every((s) => object(s) && validKnowledgeId(s.knowledgePointId) && Array.isArray(s.path) && s.path.every((p) => typeof p === "string") && typeof s.reason === "string" && typeof s.evidence === "string" && (s.autoFillEligible === undefined || typeof s.autoFillEligible === "boolean")); }
function error(v: unknown): boolean { return v === null || object(v) && typeof v.code === "string" && typeof v.message === "string"; }
export function validImportMatching(v: unknown): v is ImportMatchingContext {
  return object(v) && validKnowledgeId(v.jobId) && validKnowledgeId(v.bookId) && typeof v.importKey === "string" && nullableText(v.sourceNumber) && nullableId(v.runId) && nullableText(v.basedOnUpdatedAt) && ["queued", "running", "matched", "failed", "discarded", "confirmed"].includes(String(v.status)) && suggestions(v.suggestions) && Array.isArray(v.warnings) && v.warnings.every((w) => typeof w === "string") && error(v.error) && typeof v.stale === "boolean" && typeof v.matchingAvailable === "boolean";
}
function summary(v: unknown): asserts v is ImportJobSummary {
  if (!object(v) || !validKnowledgeId(v.id) || !validKnowledgeId(v.packageId) || !validKnowledgeId(v.bookId) || !object(v.book) || v.book.id !== v.bookId || typeof v.book.name !== "string" || typeof v.book.subject !== "string" || !count(v.book.gradeLevel) || typeof v.book.volume !== "string" || !["queued", "running", "completed", "partially_failed", "failed"].includes(String(v.status)) || !nullableId(v.runId) || !nullableText(v.runKind) || ["questionCount", "mediaCount", "matchedCount", "failedCount", "draftCount", "activeCount", "discardedCount"].some((k) => !count(v[k])) || typeof v.createdAt !== "string" || typeof v.updatedAt !== "string" || !error(v.error) || typeof v.matchingAvailable !== "boolean") fail();
}
export function parseImportJob(v: unknown): ImportJob {
  summary(v); const row = v as unknown as Record<string, unknown>;
  if (!Array.isArray(row.items) || row.items.length !== v.questionCount || typeof row.model !== "string" || typeof row.promptVersion !== "string" || row.items.some((i) => !object(i) || !validKnowledgeId(i.id) || typeof i.importKey !== "string" || !i.importKey || !nullableText(i.sourceNumber) || !nullableId(i.questionId) || ![null, "draft", "active", "archived"].includes(i.questionStatus as null | string) || !["queued", "running", "matched", "failed", "discarded", "confirmed"].includes(String(i.status)) || !nullableId(i.runId) || !nullableText(i.basedOnUpdatedAt) || !suggestions(i.suggestions) || !Array.isArray(i.warnings) || i.warnings.some((w) => typeof w !== "string") || !error(i.error) || !object(i.usage) || !count(i.attemptCount))) fail();
  if (new Set(row.items.map((i) => (i as { importKey: string }).importKey)).size !== row.items.length) fail();
  return v as ImportJob;
}
export function parseImportJobPage(v: unknown): ImportJobPage {
  if (!object(v) || !Array.isArray(v.items) || !count(v.total) || !count(v.page) || v.page === 0 || !count(v.pageSize) || v.pageSize === 0) fail();
  v.items.forEach(summary); return v as unknown as ImportJobPage;
}
export function parseImportJobCreated(v: unknown): ImportJobCreated {
  if (!object(v) || typeof v.replayed !== "boolean" || !count(v.createdQuestionCount) || !count(v.createdMediaCount)) fail();
  const job = parseImportJob(v.job);
  if (v.replayed ? v.createdQuestionCount !== 0 || v.createdMediaCount !== 0 : v.createdQuestionCount !== job.questionCount || v.createdMediaCount !== job.mediaCount) fail();
  return { ...v, job } as unknown as ImportJobCreated;
}
export function useQuestionImportJobsApi() {
  const session = useLiveSession(), path = (id: string) => `/teacher/question-import-jobs/${encodeURIComponent(id)}`;
  return {
    async list(filters: { page?: number; pageSize?: number; bookId?: string; status?: string } = {}, signal?: AbortSignal) {
      const q = new URLSearchParams(); Object.entries(filters).forEach(([k, v]) => { if (v !== undefined && v !== "") q.set(k, String(v)); });
      return parseImportJobPage(await session.authorizedRequest<unknown>(`/teacher/question-import-jobs?${q}`, { signal }));
    },
    async get(id: string, signal?: AbortSignal) { const result = parseImportJob(await session.authorizedRequest<unknown>(path(id), { signal })); if (result.id !== id) fail(); return result; },
    async create(file: File, bookId: string) { const body = new FormData(); body.append("file", file); body.append("bookId", bookId); const result = parseImportJobCreated(await session.authorizedRequest<unknown>("/teacher/question-import-jobs", { method: "POST", body })); if (result.job.bookId !== bookId) fail(); return result; },
    async run(id: string, requestId: string, action: "retry_failed" | "rematch", importKeys?: string[]): Promise<ImportJobRun> {
      const value = await session.authorizedRequest<unknown>(`${path(id)}/runs`, { method: "POST", body: { requestId, action, ...(importKeys ? { importKeys } : {}) } });
      if (!object(value) || typeof value.replayed !== "boolean" || !validKnowledgeId(value.acceptedRunId)) fail(); const job = parseImportJob(value.job); if (job.id !== id) fail(); return { job, replayed: value.replayed, acceptedRunId: value.acceptedRunId };
    },
  };
}
