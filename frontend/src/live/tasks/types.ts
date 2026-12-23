import type { PaperSummary } from "../papers/types";
export type TaskStatus = "open" | "closed";
export type TaskListStatus = TaskStatus | "active" | "all";
export type TaskAvailability = "scheduled" | "active" | "expired" | "closed";
export interface TaskTiming { opensAt: string | null; closesAt: string | null; timeLimitMinutes: number | null }
export type AnswerStatus = "not_started" | "draft" | "submitted";
export type GradingStatus = "not_submitted" | "pending" | "graded";
export interface TaskProgress { expected: number; submitted: number; pending: number; graded: number; questionCount: number; pendingAnswers: number; gradedAnswers: number }
export interface TaskClass { classId: string; name: string; schoolYear: string; gradeLevel: number; expected: number }
export interface TaskSummary extends TaskTiming { availability: TaskAvailability; taskId: string; paperId: string; title: string; paperTitle: string; subject: string; status: TaskStatus; publishedAt: string; closedAt: string | null; classes: TaskClass[]; progress: TaskProgress; readOnly?: boolean; publishedByName?: string }
export interface TaskDetail extends TaskSummary { serverNow: string; instructions: string; paper: PaperSummary; questions: { paperItemId: string; order: number; questionType: "single" | "multiple" | "judge" | "blank" | "essay"; score: number }[]; publishedBy: string }
export interface TaskPage { serverNow: string; items: TaskSummary[]; page: number; pageSize: number; total: number }
export interface TaskFilters { page: number; pageSize: number; keyword: string; status?: TaskListStatus; subject?: string; schoolYear?: string; gradeLevel?: number; gradeScope?: "teaching" | "all"; classId?: string; from?: string; to?: string; owner?: "all" | "mine" }
export interface StudentClassSelection { studentId: string; classId: string }
export interface PublishBody extends TaskTiming { requestId: string; paperId: string; expectedPaperUpdatedAt: string; classIds: string[]; title: string; instructions: string; studentIds?: string[]; studentClasses?: StudentClassSelection[] }
export interface PublishResult { task: TaskDetail; replayed: boolean }
export interface PendingPublish { version: 2; ownerId: string; body: PublishBody; phase: "pending" | "confirmed"; taskId?: string }
export interface CollectionRow { taskStudentId: string; student: { studentId: string; name: string; number: string; classId: string; className: string; schoolYear: string; gradeLevel: number }; answerStatus: AnswerStatus; startedAt: string | null; savedAt: string | null; submittedAt: string | null; gradedCount: number; questionCount: number; gradingStatus: GradingStatus; totalScore: number | null }
export interface CollectionFilters { page: number; pageSize: number; keyword: string; classId?: string; answerStatus?: AnswerStatus; gradingStatus?: GradingStatus }
export interface CollectionPage { scope: { taskId: string; classId: string | null }; items: CollectionRow[]; page: number; pageSize: number; total: number; progress: TaskProgress }
export interface CloseResult { taskId: string; status: "closed"; closedAt: string }
