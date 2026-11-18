import type { ContentBlock, QuestionType } from "../questions/types";
import type { AnswerStatus, GradingStatus } from "../tasks/types";
import type { StudentSnapshot } from "../grading/types";
export interface AnalysisLocation { view: "overview" | "matrix"; classId?: string; page: number; pageSize: number; questionPage: number; answerId?: string }
export interface AnalysisStats { expected: number; submitted: number; pending: number; graded: number; average: number | null; max: number | null; min: number | null; fullScore: number }
export interface QuestionAnalysis { paperItemId: string; order: number; questionType: QuestionType; stem: ContentBlock[]; fullScore: number; gradedCount: number; average: number | null; rate: number | null; correctRate: number | null; unanswered: number; optionCounts: Record<string, number> }
export interface DistributionBand { label: string; lowerRate: number; upperRate: number; upperInclusive: boolean; count: number }
export interface TaskAnalysis { scope: { taskId: string; classId: string | null }; asOf: string; stats: AnalysisStats; questions: QuestionAnalysis[]; distribution: DistributionBand[] }
export interface ResultQuestionHeader { paperItemId: string; order: number; questionType: QuestionType; fullScore: number }
export interface ResultCell { paperItemId: string; answerId: string | null; answerState: "not_submitted" | "unanswered" | "answered"; gradingState: "not_applicable" | "pending" | "graded"; score: number | null }
export interface ResultRow { taskStudentId: string; student: StudentSnapshot; answerStatus: AnswerStatus; gradingStatus: GradingStatus; totalScore: number | null; cells: ResultCell[] }
export interface TaskResultsPage { scope: { taskId: string; classId: string | null }; asOf: string; questions: ResultQuestionHeader[]; items: ResultRow[]; page: number; pageSize: number; total: number }
