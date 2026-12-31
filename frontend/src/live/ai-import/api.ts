import { useLiveSession } from "../session";

export type BatchStatus = "draft" | "sealed" | "needs_reseal" | "confirmed" | "withdrawn";

export interface AiBatchSummary {
  id: string;
  clientBatchId: string;
  bookId: string;
  bookName: string;
  status: BatchStatus;
  keyId: string;
  keyName: string;
  ownerAdminId: string;
  ownerName: string;
  totalCount: number;
  draftCount: number;
  skippedDuplicateCount: number;
  confirmedCount: number;
  withdrawnCount: number;
  createdAt: string;
  sealedAt: string | null;
  confirmedAt: string | null;
}

export interface AiBatchItem {
  importKey: string;
  status: string;
  questionId: string | null;
  questionStatus: string | null;
  stemPreview: string;
  sourceNote: string | null;
  warnings: unknown[];
  duplicateInfo: { questionId?: string; status?: string; stemPreview?: string } | null;
}

export interface AiBatchDetail extends AiBatchSummary {
  items: AiBatchItem[];
}

export interface AiBatchPage {
  items: AiBatchSummary[];
  page: number;
  pageSize: number;
  total: number;
}

export interface AiKey {
  id: string;
  name: string;
  ownerAdminId: string;
  ownerName: string;
  ownerLoginName: string;
  lastUsedAt: string | null;
  revokedAt: string | null;
  createdAt: string;
  revoked: boolean;
}

export interface AiKeyCreated extends AiKey {
  key: string;
}

export function useAiImportAdminApi() {
  const session = useLiveSession();
  return {
    listBatches: (page: number, signal?: AbortSignal) =>
      session.authorizedRequest<AiBatchPage>(`/admin/ai-import/batches?page=${page}&pageSize=20`, { signal }),
    readBatch: (id: string, signal?: AbortSignal) =>
      session.authorizedRequest<AiBatchDetail>(`/admin/ai-import/batches/${encodeURIComponent(id)}`, { signal }),
    listKeys: (signal?: AbortSignal) =>
      session.authorizedRequest<{ items: AiKey[] }>("/admin/ai-import/keys", { signal }),
    createKey: (name: string) =>
      session.authorizedRequest<AiKeyCreated>("/admin/ai-import/keys", { method: "POST", body: { name } }),
    revokeKey: (id: string) =>
      session.authorizedRequest<{ id: string; revoked: true }>(`/admin/ai-import/keys/${encodeURIComponent(id)}/revoke`, { method: "POST" }),
  };
}
