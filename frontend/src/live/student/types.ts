import type { ContentBlock, QuestionOption, QuestionType } from "../questions/types";
import type { TaskAvailability, TaskTiming } from "../tasks/types";
export type AnswerValue = string | string[];
export type AnswerStatus = "not_started" | "draft" | "submitted";
export interface StudentQuestion { paperItemId: string; order: number; questionType: QuestionType; stem: ContentBlock[]; options: QuestionOption[]; blankCount: number; score: number }
export interface StudentAnswer { paperItemId: string; answerId: string | null; answerContent: AnswerValue; version: number }
export interface SavedAnswer extends StudentAnswer { answerId: string; savedAt: string }
export interface Receipt { taskId: string; taskStudentId: string; title: string; status: "submitted"; submittedAt: string; submissionSource: "student" | "timeout" | "teacher_close" | null }
export interface SubmissionStatus { receipt: Receipt | null }
export interface ReceiptResult {
  receipt: Receipt;
  result: { status: "grading" } | { status: "graded"; totalScore: number; fullScore: number };
}
export interface StudentReviewPoint {
  id: string;
  name: string;
  lessonName: string;
  path?: {
    unitId: string;
    unitName: string;
    unitOrder: number;
    lessonId: string;
    lessonOrder: number;
    pointOrder: number;
  };
}
export interface StudentReviewItem {
  question: StudentQuestion;
  answerContent: AnswerValue;
  referenceAnswer: AnswerValue;
  explanation: string;
  score: number;
  knowledgePoints: StudentReviewPoint[];
}
export interface ReceiptReview extends ReceiptResult {
  review: StudentReviewItem[] | null;
}
export interface StudentSummary extends TaskTiming { taskId: string; taskStudentId: string; title: string; paperTitle: string; subject: string; taskStatus: "open" | "closed"; answerStatus: AnswerStatus; publishedAt: string; questionCount: number; fullScore: number; submittedAt: string | null; availability: TaskAvailability; effectiveDeadlineAt: string | null; autoSubmitPending: boolean; instructions?: string }
export interface StudentPage { items: StudentSummary[]; page: number; pageSize: number; total: number; serverNow: string }
export interface StudentFilters { page: number; pageSize: number; keyword: string; taskStatus?: "open" | "closed"; answerStatus?: AnswerStatus; includeInstructions?: boolean }
interface ViewBase { effectiveDeadlineAt: string | null; autoSubmitPending: boolean; taskId: string; taskStudentId: string; title: string; taskStatus: "open" | "closed"; serverNow: string; availability: TaskAvailability; readOnly: boolean; canStart: boolean; canSave: boolean; canSubmit: boolean }
export interface UnsubmittedView extends ViewBase, TaskTiming { answerStatus: "not_started" | "draft"; paperTitle: string; subject: string; instructions: string; publishedAt: string; questionCount: number; fullScore: number; questions: StudentQuestion[]; answers: StudentAnswer[]; startedAt: string | null; savedAt: string | null; effectiveDeadlineAt: string | null; autoSubmitPending: boolean }
export interface SubmittedView extends ViewBase { answerStatus: "submitted"; receipt: Receipt }
export type StudentView = UnsubmittedView | SubmittedView;
export interface VersionEntry { paperItemId: string; version: number }
