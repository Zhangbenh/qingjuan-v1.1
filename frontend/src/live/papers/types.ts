import type { DraftQuestion, QuestionContent, QuestionInputContent } from "../questions/types";
export type PaperStatus = "draft" | "locked" | "archived";
export type PaperAction = "read" | "edit" | "copy" | "archive" | "delete";
export const paperStatusLabels: Record<PaperStatus, string> = { draft: "草稿", locked: "已锁定", archived: "已归档" };
export interface PaperSummary {
  id: string; title: string; subject: string; description: string; gradeLevel?: number | null; status: PaperStatus; questionCount: number; fullScore: number;
  createdAt: string; updatedAt: string; allowedActions: PaperAction[]; readOnly?: boolean; createdByName?: string;
}
export interface PaperItem { paperItemId: string; sourceQuestionId: string | null; order: number; score: number; content: QuestionContent; explanation?: string; explanationFromQuestion?: true }
export interface PaperDetail extends PaperSummary { createdBy: string; items: PaperItem[] }
export interface PaperFilters { page: number; pageSize: number; keyword: string; subject?: string; status: PaperStatus | "all"; owner?: "all" | "mine"; gradeLevel?: number; gradeScope?: "teaching" | "all" }
export interface PaperPage { items: PaperSummary[]; page: number; pageSize: number; total: number }
export interface DraftPaperItem {
  key: string; paperItemId: string | null; sourceQuestionId: string | null; question: DraftQuestion; scoreInput: string; legacyKnowledge: boolean; explanation?: string; explanationFromQuestion?: boolean;
}
export interface PaperDraft { title: string; subject: string; description: string; gradeLevel?: number | null; items: DraftPaperItem[] }
export type PaperItemInput = { sourceQuestionId: string | null; order: number; score: number; content: QuestionInputContent; explanation?: string } &
  ({ paperItemId: string } | { paperItemId: null; clientItemKey: string });
export interface PaperBody { title: string; subject: string; description: string; gradeLevel?: number | null; items: PaperItemInput[] }
export interface PaperSaveResult { paper: PaperDetail; itemIdMap: { clientItemKey: string; paperItemId: string }[] }
