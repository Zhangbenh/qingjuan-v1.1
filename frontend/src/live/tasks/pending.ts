import { assertPending } from "./model";
import type { PendingPublish } from "./types";
const key = (ownerId: string) => `qingjuan-publish-pending:v1:${ownerId}`;
export function readPending(ownerId: string): PendingPublish | null {
  const value = sessionStorage.getItem(key(ownerId)); if (!value) return null;
  const record: unknown = JSON.parse(value);
  // Keep one owner-scoped slot. Legacy v1 represented an unrestricted task.
  if (record && typeof record === "object" && "version" in record && record.version === 1) {
    const legacy = record as Record<string, unknown>;
    const legacyBody = legacy.body;
    if (!legacyBody || typeof legacyBody !== "object" || ["opensAt", "closesAt", "timeLimitMinutes"].some(key => key in legacyBody)) throw new Error("旧发布记录包含不明确的时限字段，请先核对原任务。");
    const upgraded = { ...legacy, version: 2, body: { ...legacyBody, opensAt: null, closesAt: null, timeLimitMinutes: null } };
    assertPending(upgraded, ownerId); sessionStorage.setItem(key(ownerId), JSON.stringify(upgraded)); return upgraded;
  }
  assertPending(record, ownerId); return record;
}
export function writePending(record: PendingPublish) { assertPending(record, record.ownerId); sessionStorage.setItem(key(record.ownerId), JSON.stringify(record)); }
export function clearPending(ownerId: string, requestId?: string) {
  if (requestId !== undefined) { const record = readPending(ownerId); if (!record || record.body.requestId !== requestId || record.phase === "confirmed") return false; }
  sessionStorage.removeItem(key(ownerId)); return true;
}
