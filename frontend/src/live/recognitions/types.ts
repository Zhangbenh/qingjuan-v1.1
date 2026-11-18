export type RecognitionStatus = "queued" | "running" | "completed" | "partially_failed" | "failed";
export interface RecognitionServiceStatus { configured: boolean; model: string }
export interface RecognitionSummary {
  id: string; requestId: string; subject: string; bookId: string; status: RecognitionStatus;
  totalImages: number; succeededImages: number; failedImages: number; discardedImages: number;
  draftCount: number; activeCount: number; createdAt: string; updatedAt: string;
}
export interface KnowledgeSuggestion { pointId: string; name: string; reason: string; evidence: string; evidenceSource?: "printed_text" | "visual_observation"; observationId?: string; evidenceId?: string }
export interface VisualObservation { id: string; location: string; text: string; mediaIds?: string[] }
export interface EvidenceAnchor { id: string; source: "printed_text" | "visual_observation"; text: string; observationId?: string }
export interface KnowledgeDiagnostics { candidateCount: number; rejected: { index: number; code: string }[]; anchors?: EvidenceAnchor[] }
export interface QualityIssue {
  id: string; code: string; field: string; location: string; message: string;
  severity: "blocking" | "warning"; requiresEdit: boolean; state: "open" | "resolved" | "acknowledged";
  source?: "rule" | "model" | "system"; regionIds?: string[]; resolution?: Record<string, unknown>;
}
export interface QualityRegion { id: string; label: string; location: string; field?: string; blockIndex?: number; bbox?: [number, number, number, number]; kind: "image" | "text" | "candidate"; mediaIds?: string[] }
export interface QualityAttempt { attempt: number; stage: "review" | "repair"; outcome: "passed" | "issues" | "invalid" | "unavailable"; changes?: string[]; message?: string }
export interface RecognitionQuality { version: 1; revision: string; status: "pending" | "needs_review" | "checked"; contentHash: string; reviewedContentHash: string | null; issues: QualityIssue[]; regions: QualityRegion[]; attempts: QualityAttempt[]; reviewedAt: string | null }
export interface QualityReviewInput { expectedRevision: string; issueIds: string[]; confirmSource: boolean; note: string }
export interface RecognitionItem {
  itemKey: string; fileId: string; fileName: string; status: "pending" | "running" | "succeeded" | "failed" | "discarded";
  questionId: string | null; sourceUrl: string; originalResult: unknown; latestResult: unknown;
  suggestions: KnowledgeSuggestion[]; warnings: string[]; error: { code: string; message: string } | null;
  visualObservations?: VisualObservation[]; knowledgeDiagnostics?: KnowledgeDiagnostics | null; quality?: RecognitionQuality | null; suggestedQuality?: RecognitionQuality | null;
  answerSource: "extracted" | "ai_suggested" | "unknown" | null; basedOnUpdatedAt: string | null;
}
export interface RecognitionJob extends RecognitionSummary {
  runId: string | null; runKind: string | null; items: RecognitionItem[]; service: RecognitionServiceStatus;
}
export interface RecognitionPage { items: RecognitionSummary[]; page: number; pageSize: number; total: number; service: RecognitionServiceStatus }
export const recognitionLabels: Record<RecognitionStatus, string> = { queued: "等待识别", running: "识别中", completed: "识别完成", partially_failed: "部分失败", failed: "识别失败" };
export const recognitionItemLabels = { pending: "等待识别", running: "识别中", succeeded: "已生成题目", failed: "识别失败", discarded: "草稿已丢弃" };
export const answerSourceLabels = { extracted: "原资料提取", ai_suggested: "AI推断，待教师核对", unknown: "来源待确定" };
