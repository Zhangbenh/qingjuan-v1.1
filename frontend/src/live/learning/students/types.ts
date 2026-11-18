import type { StudentSnapshot } from "../../grading/types";
import type { AnswerStatus, GradingStatus } from "../../tasks/types";
export interface LearningClass { classId: string; name: string; schoolYear: string; gradeLevel: number }
export interface LearningClassOption extends LearningClass { current: boolean; historical: boolean }
export interface LearningStudent { studentId: string; name: string; number: string; identitySource: "current" | "history"; currentClass: LearningClass | null; historicalClass: LearningClass | null; lastTaskAt: string | null; lastSubject: string | null }
export interface StudentFilters { keyword: string; classId?: string; page: number; pageSize: number }
export interface LearningStudentPage { items: LearningStudent[]; classes: LearningClassOption[]; subjects: string[]; page: number; pageSize: number; total: number; asOf: string }
export interface StudentAnalysisFilters { subject: string; from: string; to: string; page: number; pageSize: number }
export type KnowledgePerformanceView = "unit" | "lesson" | "point";
export interface StudentAnalysisLocation extends StudentAnalysisFilters { knowledgeView: KnowledgePerformanceView; knowledgePage: number; taskId?: string; answerId?: string }
export interface StudentLearningTask { taskId: string; taskStudentId: string; title: string; paperId: string; paperTitle: string; subject: string; publishedAt: string; student: StudentSnapshot; answerStatus: AnswerStatus; gradingStatus: GradingStatus; submittedAt: string | null; questionCount: number; gradedCount: number; fullScore: number; totalScore: number | null; scoreRate: number | null }
export interface StudentKnowledgePerformance { nodeId: string; nodeType: "book" | "unit" | "lesson" | "point"; parentId: string | null; name: string; sortOrder: number; scoreSum: number; fullScoreSum: number; rate: number; answerCount: number; taskCount: number }
export interface StudentLearningAnalysis { student: LearningStudent; scope: { studentId: string; subject: string; from: string; to: string }; asOf: string; stats: { assigned: number; submitted: number; pending: number; graded: number; averageRate: number | null }; knowledgeCoverage: { gradedAnswers: number; classifiedAnswers: number; unclassifiedAnswers: number; unclassifiedTasks: number }; knowledge: StudentKnowledgePerformance[]; items: StudentLearningTask[]; page: number; pageSize: number; total: number }
