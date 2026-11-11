export type QuestionType = "single" | "multiple" | "judge" | "blank" | "essay";
export const questionLabels: Record<QuestionType, string> = { single: "单选题", multiple: "多选题", judge: "判断题", blank: "填空题", essay: "简答题" };
export interface TextBlock { type: "text"; text: string }
export interface ImageBlock { type: "image"; mediaId: string; alt?: string }
export type ContentBlock = TextBlock | ImageBlock;
export type DraftBlock = ContentBlock | { type: "image"; mediaId: string; alt?: string; assetKey: string };
export interface QuestionOption<B = ContentBlock> { id: string; content: B[] }
export interface QuestionContent<B = ContentBlock> {
  questionType: QuestionType; subject: string; stem: B[]; options: QuestionOption<B>[];
  blankCount: number; referenceAnswer: string | string[]; rubric: string; knowledgeTags: string[];
}
export interface QuestionBody { content: QuestionContent; defaultScore: number }
export type QuestionAction = "read" | "edit" | "archive" | "restore";
export interface QuestionDetail extends QuestionBody {
  id: string; status: "active" | "archived"; createdBy: string; createdAt: string; updatedAt: string; allowedActions: QuestionAction[];
}
export interface QuestionSummary {
  id: string; questionType: QuestionType; subject: string; stemPreview: string; knowledgeTags: string[];
  defaultScore: number; status: "active" | "archived"; updatedAt: string; allowedActions: QuestionAction[];
}
export interface QuestionFilters {
  page: number; pageSize: number; keyword: string; questionType?: QuestionType; subject?: string;
  status: "active" | "archived" | "all"; knowledgeTag?: string;
}
export interface QuestionPage { items: QuestionSummary[]; page: number; pageSize: number; total: number }
export interface MediaUpload { mediaId: string; originalName: string; mimeType: string; sizeBytes: number; contentUrl: string; createdAt: string }
export interface MediaAsset {
  key: string; file: File; previewUrl: string; mediaId?: string;
  status: "validating" | "ready" | "uploading" | "uploaded" | "failed" | "uncertain"; error: string;
}
export interface DraftQuestion { content: QuestionContent<DraftBlock>; defaultScore: number }
export interface ImageChoice { key: string; block: DraftBlock; label: string }
