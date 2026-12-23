import type { StudentSnapshot } from "../../grading/types";
import type { AnswerStatus, GradingStatus } from "../../tasks/types";
export interface LearningClass { classId: string; name: string; schoolYear: string; gradeLevel: number }
export interface LearningClassOption extends LearningClass { current: boolean; historical: boolean }
export interface LearningStudent { studentId: string; name: string; number: string; identitySource: "current" | "history"; currentClass: LearningClass | null; historicalClass: LearningClass | null; lastTaskAt: string | null; lastSubject: string | null }
export interface StudentFilters { keyword: string; classId?: string; subject?: string; gradeLevel?: number; gradeScope?: "teaching" | "all"; page: number; pageSize: number }
export interface LearningStudentPage { items: LearningStudent[]; classes: LearningClassOption[]; subjects: string[]; page: number; pageSize: number; total: number; asOf: string }
export type RecentScoreStatus = "graded" | "pending" | "unsubmitted" | "no_task";
export interface RecentScore {
  scoreRate: number | null;
  gradedCount: number;
  status: RecentScoreStatus;
}
export interface LearningStudentCard { student: LearningStudent; recent: RecentScore }
export interface LearningStudentGroup { class: LearningClassOption; students: LearningStudentCard[] }
export interface LearningStudentClassPage extends Omit<LearningStudentPage, "items"> {
  subject: string | null;
  groups: LearningStudentGroup[];
}
export interface StudentAnalysisFilters { subject: string; from: string; to: string; page: number; pageSize: number }
export type KnowledgePerformanceView = "unit" | "lesson" | "point";
export interface StudentAnalysisLocation extends StudentAnalysisFilters { knowledgeView: KnowledgePerformanceView; knowledgePage: number; knowledgeNode?: string; taskId?: string; answerId?: string; paperReturn?: string; paperTitle?: string; returnTo?: string }
export interface StudentLearningTask { taskId: string; taskStudentId: string; title: string; paperId: string; paperTitle: string; subject: string; publishedAt: string; student: StudentSnapshot; answerStatus: AnswerStatus; gradingStatus: GradingStatus; submittedAt: string | null; questionCount: number; gradedCount: number; fullScore: number; totalScore: number | null; scoreRate: number | null }
export interface StudentRecentGrade {
  taskId: string;
  title: string;
  publishedAt: string;
  fullScore: number;
  totalScore: number;
  scoreRate: number;
}
export interface StudentRecentLossPoint {
  nodeId: string;
  lossCount: number;
  lostScore: number;
}
export type StudentPointAnswerMode = "recent-losses" | "all";
export interface StudentPointAnswerFilters {
  subject: string;
  mode: StudentPointAnswerMode;
  from?: string;
  to?: string;
  page: number;
  pageSize: number;
}
export interface StudentPointAnswerTarget {
  studentId: string;
  pointId: string;
  name: string;
  path: string;
  subject: string;
  from: string;
  to: string;
  mode: StudentPointAnswerMode;
}
export interface StudentPointAnswer {
  answerId: string;
  taskId: string;
  taskStudentId: string;
  paperItemId: string;
  taskTitle: string;
  submittedAt: string;
  order: number;
  score: number | null;
  fullScore: number;
  hasAnswer: boolean;
}
export interface StudentPointAnswerPage {
  revision: string;
  items: StudentPointAnswer[];
  page: number;
  pageSize: number;
  total: number;
}
export interface StudentKnowledgePerformance { nodeId: string; nodeType: "book" | "unit" | "lesson" | "point"; parentId: string | null; name: string; sortOrder: number; scoreSum: number; fullScoreSum: number; rate: number; answerCount: number; taskCount: number }
export interface StudentLearningAnalysis { student: LearningStudent; scope: { studentId: string; subject: string; from: string; to: string }; asOf: string; stats: { assigned: number; submitted: number; pending: number; graded: number; averageRate: number | null }; recent: { averageRate: number | null; items: StudentRecentGrade[] }; recentLossPoints: StudentRecentLossPoint[]; knowledgeCoverage: { gradedAnswers: number; classifiedAnswers: number; unclassifiedAnswers: number; unclassifiedTasks: number }; knowledge: StudentKnowledgePerformance[]; items: StudentLearningTask[]; page: number; pageSize: number; total: number }
