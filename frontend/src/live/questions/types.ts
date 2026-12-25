import type { KnowledgeSuggestion, VisualObservation, KnowledgeDiagnostics, RecognitionQuality, QualityReviewInput } from "../recognitions/types";
import type { KnowledgeGroups } from "../knowledge/types";
import type { ImportMatchingContext, MatchingReview } from "../question-imports/types";
export type QuestionType = "single" | "multiple" | "judge" | "blank" | "essay";
export const questionLabels: Record<QuestionType, string> = { single: "单选题", multiple: "多选题", judge: "判断题", blank: "填空题", essay: "简答题" };
export interface TextBlock { type: "text"; text: string }
export interface ImageBlock { type: "image"; mediaId: string; alt?: string }
export type ContentBlock = TextBlock | ImageBlock;
export type DraftBlock = ContentBlock | { type: "image"; mediaId: string; alt?: string; assetKey: string };
export interface QuestionOption<B = ContentBlock> { id: string; content: B[] }
export interface QuestionContent<B = ContentBlock> {
  questionType: QuestionType; subject: string; stem: B[]; options: QuestionOption<B>[];
  blankCount: number; referenceAnswer: string | string[]; rubric: string; explanation?: string; knowledgePointIds: string[]; knowledgeGroups?: KnowledgeGroups; knowledgeTags?: string[];
}
export type QuestionInputContent = Omit<QuestionContent, "knowledgeGroups" | "knowledgeTags">;
export interface QuestionBody { content: QuestionInputContent; defaultScore: number }
export interface IncompleteQuestionContent<B = ContentBlock> extends Omit<QuestionContent<B>, "questionType" | "blankCount" | "referenceAnswer"> { questionType: QuestionType | null; blankCount: number | null; referenceAnswer: string | string[] | null }
export interface IncompleteQuestion { content: IncompleteQuestionContent<DraftBlock>; defaultScore: number | null }
export interface DraftQuestionBody { content: Omit<IncompleteQuestionContent, "knowledgeGroups" | "knowledgeTags">; defaultScore: number | null; status?: "draft"; qualityReview?: QualityReviewInput; knowledgeMatchingReview?: MatchingReview }
export type QuestionAction = "read" | "edit" | "archive" | "restore" | "activate" | "delete";
export interface QuestionRecognition {
  jobId: string; itemKey: string; fileId: string; fileName: string; sourceUrl: string;
  originalResult: unknown; latestResult: { content: IncompleteQuestionContent; defaultScore: number | null } | null;
  suggestions: KnowledgeSuggestion[];
  visualObservations?: VisualObservation[]; knowledgeDiagnostics?: KnowledgeDiagnostics | null; quality?: RecognitionQuality | null; suggestedQuality?: RecognitionQuality | null;
  warnings: string[]; error: { code: string; message: string } | null;
  answerSource: "extracted" | "ai_suggested" | "unknown" | null; basedOnUpdatedAt: string | null;
}
interface QuestionIdentity { id: string; createdBy: string; createdAt: string; updatedAt: string; allowedActions: QuestionAction[]; recognition?: QuestionRecognition | null; importMatching?: ImportMatchingContext | null }
export type QuestionDetail = QuestionIdentity & ({ status: "active" | "archived"; content: QuestionContent; defaultScore: number } | { status: "draft"; content: IncompleteQuestionContent; defaultScore: number | null });
export type CompleteQuestionDetail = Extract<QuestionDetail, { status: "active" | "archived" }>;
export interface QuestionFace { stem: ContentBlock[]; options: QuestionOption[]; blankCount: number | null; truncated: boolean }
export interface RecentlyUsedPaper { paperId: string; paperTitle: string }
export interface QuestionSummary {
  id: string; questionType: QuestionType | null; subject: string; stemPreview: string; knowledgeTags: string[]; knowledgeGroups?: KnowledgeGroups; knowledgePointIds?: string[];
  defaultScore: number | null; status: "draft" | "active" | "archived"; updatedAt: string; allowedActions: QuestionAction[];
  face?: QuestionFace; recentlyUsed?: RecentlyUsedPaper | null;
}
export interface QuestionFilters {
  page: number; pageSize: number; keyword: string; questionType?: QuestionType; subject?: string;
  status: "draft" | "active" | "archived" | "all"; knowledgeNodeIds?: string[]; knowledgeMatch?: "any" | "all";
  order?: "created";
  includeFace?: true;
  includeRecentlyUsed?: true;
  hideRecentlyUsed?: true;
  exceptPaperId?: string;
  gradeLevel?: number;
}
export interface QuestionPage { items: QuestionSummary[]; page: number; pageSize: number; total: number }
export interface MediaUpload { mediaId: string; originalName: string; mimeType: string; sizeBytes: number; contentUrl: string; createdAt: string }
export interface MediaAsset {
  key: string; file: File; previewUrl: string; mediaId?: string;
  status: "validating" | "ready" | "uploading" | "uploaded" | "failed" | "uncertain"; error: string;
}
export interface DraftQuestion { content: QuestionContent<DraftBlock>; defaultScore: number }
export interface ImageChoice { key: string; block: DraftBlock; label: string }
