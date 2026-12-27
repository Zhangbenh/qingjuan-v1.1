import type { ContentBlock, DraftQuestion, QuestionContent, QuestionInputContent, QuestionFace, QuestionOption } from "../questions/types";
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
export interface PointCount { pointId: string; count: number }
export interface KeptQuestion { questionId: string; pointId: string }
export interface AutoAssemblyScopeBody {
  subject: string; pointIds: string[];
  excludeQuestionIds?: string[]; exceptPaperId?: string | null; totalCount?: number | null; pointCounts?: PointCount[] | null;
  lockedQuestions?: KeptQuestion[];
  gradeLevel?: number | null;
}
export interface AutoAssemblyPoint {
  pointId: string; pointName: string; lessonId: string; lessonName: string;
  unitId: string; unitName: string; bookId: string; bookName: string; usableCount: number;
}
export interface AutoAssemblyScope { usableCount: number; maxCount: number; points: AutoAssemblyPoint[]; allocation: PointCount[] | null }
export interface AutoAssemblyDrawBody {
  subject: string; pointCounts: PointCount[]; excludeQuestionIds?: string[];
  lockedQuestions?: KeptQuestion[]; keepQuestions?: KeptQuestion[];
  replaceQuestionId?: string | null; replacePointId?: string | null; exceptPaperId?: string | null;
  gradeLevel?: number | null;
}
export interface AutoAssemblyDrawItem {
  questionId: string; pointId: string; pointName: string; lessonId: string; lessonName: string; unitId: string; unitName: string;
  questionType: string | null; stemPreview: string; defaultScore: number | null;
  face: QuestionFace; stem: ContentBlock[]; options: QuestionOption[]; blankCount: number;
  referenceAnswer: string | string[]; rubric: string; explanation: string;
  recentlyUsed?: { paperId: string; paperTitle: string } | null;
}
export interface AutoAssemblyDraw { items: AutoAssemblyDrawItem[]; total: number }
export type AutoAssemblyMasteryScope = "grade" | "class";
export type AutoAssemblyMasteryBand = "weak" | "consolidate" | "untested" | "strong";
export interface AutoAssemblyMasteryBody {
  subject: string; pointIds: string[]; gradeLevel: number;
  scope: AutoAssemblyMasteryScope; classId?: string | null;
  excludeQuestionIds?: string[]; exceptPaperId?: string | null;
}
export interface AutoAssemblyMasteryPoint {
  pointId: string; usableCount: number; questionIds: string[]; scoreRate: number | null;
  testedQuestionCount: number; answerCount: number; band: AutoAssemblyMasteryBand;
}
export interface AutoAssemblyMastery {
  scope: AutoAssemblyMasteryScope; classId: string | null; gradeLevel: number; subject: string;
  points: AutoAssemblyMasteryPoint[];
}
