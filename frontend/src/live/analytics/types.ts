import type { ContentBlock, QuestionType } from "../questions/types";
import type { AnswerStatus, GradingStatus } from "../tasks/types";
import type { StudentSnapshot } from "../grading/types";
export type StudentResultSort = "number" | "score_asc" | "score_desc";
export type QuestionResultSort = "paper" | "rate_asc" | "rate_desc";
export interface AnalysisLocation { view?: "overview" | "matrix"; matrixDisplay?: "table"; classId?: string; page: number; pageSize: number; questionPage: number; answerId?: string; detailPage?: number; scoreSort?: StudentResultSort; detailSort?: StudentResultSort; questionSort?: QuestionResultSort; taskStudentId?: string; paperItemId?: string; returnTo?: string }
export type StudentResultsFilters = Pick<AnalysisLocation, "classId" | "page" | "pageSize"> & { sort?: StudentResultSort };
export interface AnalysisStats { expected: number; submitted: number; pending: number; graded: number; average: number | null; max: number | null; min: number | null; fullScore: number }
export interface QuestionAnalysis { paperItemId: string; order: number; questionType: QuestionType; stem: ContentBlock[]; fullScore: number; gradedCount: number; average: number | null; rate: number | null; correctRate: number | null; unanswered: number; optionCounts: Record<string, number> }
export interface DistributionBand { label: string; lowerRate: number; upperRate: number; upperInclusive: boolean; count: number }
export interface TaskAnalysis { scope: { taskId: string; classId: string | null }; asOf: string; stats: AnalysisStats; questions: QuestionAnalysis[]; distribution: DistributionBand[] }
export type QuestionRespondentSelection =
  | { group: "option"; optionId: string }
  | { group: "answered" | "unanswered"; optionId?: never };
export type QuestionRespondentFilters = QuestionRespondentSelection & { classId?: string; page: number; pageSize: number };
export interface QuestionRespondent {
  taskStudentId: string;
  studentId: string;
  name: string;
  number: string;
  classId: string;
  className: string;
}
export interface QuestionRespondentsPage {
  scope: { taskId: string; classId: string | null; paperItemId: string; group: QuestionRespondentSelection["group"]; optionId: string | null };
  asOf: string;
  page: number;
  pageSize: number;
  total: number;
  items: QuestionRespondent[];
}
export interface ResultQuestionHeader { paperItemId: string; order: number; questionType: QuestionType; fullScore: number }
export interface ResultCell { paperItemId: string; answerId: string | null; answerState: "not_submitted" | "unanswered" | "answered"; gradingState: "not_applicable" | "pending" | "graded"; score: number | null }
export interface ResultRow { taskStudentId: string; student: StudentSnapshot; answerStatus: AnswerStatus; gradingStatus: GradingStatus; totalScore: number | null; cells: ResultCell[] }
export interface TaskResultsPage { scope: { taskId: string; classId: string | null }; asOf: string; questions: ResultQuestionHeader[]; items: ResultRow[]; page: number; pageSize: number; total: number }
