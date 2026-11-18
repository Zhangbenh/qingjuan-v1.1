import { validKnowledgeId } from "../knowledge/types";
export interface PendingRecognitionRun { requestId: string; mode: "retry_failed" | "recognize" | "knowledge" | "quality"; expectedUpdatedAt: string; itemKeys?: string[] }
const key = (owner: string | null, jobId: string) => `qingjuan-recognition-run-v1:${owner}:${jobId}`;
export function readPendingRun(owner: string | null, jobId: string): PendingRecognitionRun | null {
  try {
    const raw = sessionStorage.getItem(key(owner, jobId)); if (!raw) return null;
    const value = JSON.parse(raw);
    if (!validKnowledgeId(value.requestId) || !["retry_failed", "recognize", "knowledge", "quality"].includes(value.mode) || typeof value.expectedUpdatedAt !== "string" || value.itemKeys !== undefined && (!Array.isArray(value.itemKeys) || value.itemKeys.some((item: unknown) => typeof item !== "string" || !item || item.length > 100))) return null;
    return value;
  } catch { return null; }
}
export function savePendingRun(owner: string | null, jobId: string, value: PendingRecognitionRun) { sessionStorage.setItem(key(owner, jobId), JSON.stringify(value)); }
export function clearPendingRun(owner: string | null, jobId: string) { try { sessionStorage.removeItem(key(owner, jobId)); } catch { /* no sensitive payload persists */ } }
