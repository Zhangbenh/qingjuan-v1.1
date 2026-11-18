import { LiveApiError } from "../http";
import { useLiveSession } from "../session";
import { assertRecognitionAvailable } from "./archive";
import { validQuality } from "./quality";
import { validKnowledgeId } from "../knowledge/types";
import type { RecognitionJob, RecognitionPage, RecognitionSummary } from "./types";
const object = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);
const counts = ["totalImages", "succeededImages", "failedImages", "discardedImages", "draftCount", "activeCount"];
function fail(): never { throw new LiveApiError(200, "INVALID_RESPONSE", "识别任务响应不完整，请重新读取核对，勿重复创建。"); }
function summary(v: unknown): asserts v is RecognitionSummary {
  if (!object(v) || !validKnowledgeId(v.id) || !validKnowledgeId(v.requestId) || !validKnowledgeId(v.bookId) || typeof v.subject !== "string" || !["queued", "running", "completed", "partially_failed", "failed"].includes(String(v.status)) || counts.some((k) => !Number.isSafeInteger(v[k]) || Number(v[k]) < 0 || Number(v[k]) > 10) || Number(v.totalImages) < 1 || typeof v.createdAt !== "string" || typeof v.updatedAt !== "string") fail();
}
function service(v: unknown) { if (!object(v) || typeof v.configured !== "boolean" || typeof v.model !== "string") fail(); }
function reviewFields(item: Record<string, unknown>): boolean {
  if (!validQuality(item.quality) || !validQuality(item.suggestedQuality)) return false;
  if (Array.isArray(item.suggestions) && item.suggestions.some((entry) => !object(entry) || entry.evidenceSource !== undefined && !["printed_text", "visual_observation"].includes(String(entry.evidenceSource)) || entry.observationId !== undefined && typeof entry.observationId !== "string" || entry.evidenceId !== undefined && typeof entry.evidenceId !== "string")) return false;
  if (item.visualObservations !== undefined && (!Array.isArray(item.visualObservations) || item.visualObservations.length > 20 || item.visualObservations.some((entry) => !object(entry) || ["id", "location", "text"].some((key) => typeof entry[key] !== "string") || entry.mediaIds !== undefined && (!Array.isArray(entry.mediaIds) || entry.mediaIds.length > 4 || entry.mediaIds.some((id) => !validKnowledgeId(id)))))) return false;
  const diagnostic = item.knowledgeDiagnostics;
  if (diagnostic !== undefined && diagnostic !== null && (!object(diagnostic) || !Number.isSafeInteger(diagnostic.candidateCount) || Number(diagnostic.candidateCount) < 0 || !Array.isArray(diagnostic.rejected) || diagnostic.rejected.some((entry) => !object(entry) || !Number.isSafeInteger(entry.index) || Number(entry.index) < 0 || typeof entry.code !== "string"))) return false;
  if (object(diagnostic) && diagnostic.anchors !== undefined && (!Array.isArray(diagnostic.anchors) || diagnostic.anchors.length > 60 || diagnostic.anchors.some((entry) => !object(entry) || typeof entry.id !== "string" || !["printed_text", "visual_observation"].includes(String(entry.source)) || typeof entry.text !== "string" || entry.observationId !== undefined && typeof entry.observationId !== "string"))) return false;
  return true;
}
export function parseRecognitionPage(v: unknown): RecognitionPage {
  if (!object(v) || !Array.isArray(v.items) || !Number.isSafeInteger(v.total) || Number(v.total) < 0 || !Number.isSafeInteger(v.page) || Number(v.page) < 1 || !Number.isSafeInteger(v.pageSize) || Number(v.pageSize) < 1) fail();
  v.items.forEach(summary); service(v.service); return v as unknown as RecognitionPage;
}
export function parseRecognitionJob(v: unknown): RecognitionJob {
  summary(v); const row = v as unknown as Record<string, unknown>;
  if (!Array.isArray(row.items) || row.items.length !== v.totalImages || row.items.some((item) => !object(item) || !reviewFields(item) || typeof item.itemKey !== "string" || !item.itemKey || !validKnowledgeId(item.fileId) || typeof item.fileName !== "string" || !["pending", "running", "succeeded", "failed", "discarded"].includes(String(item.status)) || item.questionId !== null && !validKnowledgeId(item.questionId) || !Array.isArray(item.suggestions) || item.suggestions.some((s) => !object(s) || !validKnowledgeId(s.pointId) || ["name", "reason", "evidence"].some((key) => typeof s[key] !== "string")) || !Array.isArray(item.warnings) || item.warnings.some((w) => typeof w !== "string"))) fail();
  if (new Set(row.items.map((item) => (item as { itemKey: string }).itemKey)).size !== row.items.length) fail();
  service(row.service); return v as RecognitionJob;
}
export function useRecognitionApi() {
  assertRecognitionAvailable();
  const session = useLiveSession(), path = (id: string) => `/teacher/question-recognitions/${encodeURIComponent(id)}`;
  return {
    async list(filters: { page?: number; pageSize?: number; status?: string; requestId?: string } = {}, signal?: AbortSignal) {
      const q = new URLSearchParams(); Object.entries(filters).forEach(([k, v]) => { if (v !== undefined && v !== "") q.set(k, String(v)); });
      return parseRecognitionPage(await session.authorizedRequest<unknown>(`/teacher/question-recognitions?${q}`, { signal }));
    },
    async get(id: string, signal?: AbortSignal) { const result = parseRecognitionJob(await session.authorizedRequest<unknown>(path(id), { signal })); if (result.id !== id) fail(); return result; },
    async create(files: File[], requestId: string, subject: string, bookId: string) {
      const body = new FormData(); body.append("requestId", requestId); body.append("subject", subject); body.append("bookId", bookId); files.forEach((file) => body.append("files", file));
      const result = parseRecognitionJob(await session.authorizedRequest<unknown>("/teacher/question-recognitions", { method: "POST", body }));
      if (result.requestId !== requestId || result.bookId !== bookId || result.subject !== subject) fail(); return result;
    },
    async run(id: string, requestId: string, mode: "retry_failed" | "recognize" | "knowledge" | "quality", expectedUpdatedAt: string, itemKeys?: string[]) {
      const result = parseRecognitionJob(await session.authorizedRequest<unknown>(`${path(id)}/runs`, { method: "POST", body: { requestId, mode, expectedUpdatedAt, ...(itemKeys ? { itemKeys } : {}) } }));
      if (result.id !== id) fail(); return result;
    },
    file: (id: string, fileId: string, signal?: AbortSignal) => session.authorizedRequest<Blob>(`${path(id)}/files/${encodeURIComponent(fileId)}`, { responseType: "blob", signal }),
  };
}
