import type { QuestionContent } from "../questions/types";
import type { CollectionRow, TaskProgress } from "../tasks/types";
export type Mode = "student" | "question";
export type ReviewStatus = "pending" | "graded" | "all";
export type StudentSnapshot = CollectionRow["student"];
export interface GradingDraft { score: number | null; comment: string; authorId: string; savedAt: string }
export interface TeacherAnswer { answerId: string; taskId: string; taskStudentId: string; paperItemId: string; student: StudentSnapshot; order: number; question: QuestionContent; fullScore: number; answerContent: string | string[]; version: number; score: number | null; comment: string; gradedBy: string | null; gradedAt: string | null; gradingSource: "auto" | "teacher" | null; gradingDraft: GradingDraft | null; updatedAt: string }
export interface Submission { taskId: string; taskStudentId: string; student: StudentSnapshot; submittedAt: string; fullScore: number; questionCount: number; gradedCount: number; gradingStatus: "pending" | "graded"; totalScore: number | null; answers: TeacherAnswer[] }
export interface StudentQueueItem { taskStudentId: string; student: StudentSnapshot; questionCount: number; gradedQuestionCount: number; pendingQuestionCount: number; totalScore: number | null; submittedAt: string }
export interface QuestionQueueItem { answerId: string; taskStudentId: string; paperItemId: string; student: StudentSnapshot; score: number | null; hasConfirmedGrade: boolean; hasDraft: boolean; version: number; submittedAt: string }
export interface QueueCounts { submittedStudents: number; pendingStudents: number; gradedStudents: number; pendingAnswers: number; gradedAnswers: number }
export interface QueueFilters { mode: Mode; classId?: string; paperItemId?: string; reviewStatus: ReviewStatus; pageSize: number; cursor?: string; after?: string }
export interface GradingLocation extends QueueFilters { taskStudentId?: string; answerId?: string }
export interface GradingQueue { mode: Mode; scope: { taskId: string; classId: string | null; paperItemId: string | null; reviewStatus: ReviewStatus }; counts: QueueCounts; nextCursor: string | null; totalItems: number; items: (StudentQueueItem | QuestionQueueItem)[] }
export interface GradeInput { score: number | null; comment: string; expectedVersion: number }
export interface GradeResult { answer: TeacherAnswer; progress: TaskProgress }
export interface Mutation { kind: "draft" | "discard" | "confirm"; answerId: string; taskStudentId: string; paperItemId: string; expectedVersion: number; revision: number; score: number | null; comment: string }
