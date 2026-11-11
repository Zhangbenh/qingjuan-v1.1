export type QuestionType = "single" | "multiple" | "judge" | "blank" | "essay";
export const questionLabels: Record<QuestionType, string> = {
  single: "单选题",
  multiple: "多选题",
  judge: "判断题",
  blank: "填空题",
  essay: "简答题",
};
export type Answer = string | string[];
export interface Option {
  id: string;
  text: string;
}
export interface Question {
  id: string;
  type: QuestionType;
  stem: string;
  options: Option[];
  blanks: number;
  reference: Answer;
  rubric: string;
  tags: string[];
  mediaIds: string[];
  defaultScore: number;
}
export interface PaperItem extends Question {
  sourceId: string;
  score: number;
}
export interface Paper {
  id: string;
  title: string;
  description: string;
  items: PaperItem[];
  updatedAt: string;
}
export interface Classroom {
  id: string;
  name: string;
  description: string;
}
export interface Student {
  id: string;
  name: string;
  number: string;
  classId: string;
}
export interface Task {
  id: string;
  title: string;
  instructions: string;
  paper: Paper;
  classIds: string[];
  roster: Student[];
  status: "open" | "closed";
  publishedAt: string;
}
export interface Attempt {
  id: string;
  taskId: string;
  studentId: string;
  answers: Record<string, Answer>;
  status: "draft" | "submitted";
  startedAt: string;
  savedAt: string;
  submittedAt?: string;
}
export interface Grade {
  attemptId: string;
  questionId: string;
  score: number;
  comment: string;
  savedAt: string;
  source: "auto" | "teacher";
}
export interface GradeDraft {
  attemptId: string;
  questionId: string;
  score: number | null;
  comment: string;
  savedAt: string;
}
export interface DemoIdentity {
  role: "teacher" | "student";
  studentId?: string;
}
export interface CollectionRow {
  student: Student;
  attempt?: Attempt;
  gradedCount: number;
  totalQuestions: number;
  totalScore: number | null;
}
export interface TaskStats {
  expected: number;
  submitted: number;
  pending: number;
  graded: number;
  average: number | null;
  max: number | null;
  min: number | null;
  fullScore: number;
}
export interface QuestionStat {
  question: PaperItem;
  gradedCount: number;
  average: number | null;
  rate: number | null;
  correctRate: number | null;
  unanswered: number;
  optionCounts: Record<string, number>;
}
export interface Analysis {
  stats: TaskStats;
  rows: CollectionRow[];
  questions: QuestionStat[];
  distribution: { label: string; count: number }[];
}
export interface StudentQuestion {
  id: string;
  type: QuestionType;
  stem: string;
  options: Option[];
  blanks: number;
  mediaIds: string[];
  score: number;
}
export interface StudentTask {
  id: string;
  title: string;
  instructions: string;
  status: "open" | "closed";
  publishedAt: string;
  fullScore: number;
  questions: StudentQuestion[];
  attempt?: Attempt;
}
export interface GradeEntry {
  attempt: Attempt;
  student: Student;
  question: PaperItem;
  grade?: Grade;
  draft?: GradeDraft;
}
export interface DemoState {
  schemaVersion: 1;
  questions: Question[];
  papers: Paper[];
  classes: Classroom[];
  students: Student[];
  tasks: Task[];
  attempts: Attempt[];
  grades: Grade[];
  gradeDrafts: GradeDraft[];
}
export const fullScore = (paper: Paper) =>
  paper.items.reduce((sum, q) => sum + q.score, 0);
export const isAnswered = (answer: Answer | undefined) =>
  Array.isArray(answer)
    ? answer.some((v) => v.trim() !== "")
    : !!answer?.trim();
export const blankAnswer = (q: {
  type: QuestionType;
  blanks: number;
}): Answer =>
  q.type === "multiple"
    ? []
    : q.type === "blank"
      ? Array.from({ length: q.blanks }, () => "")
      : "";
export const uid = (prefix: string) => `${prefix}-${crypto.randomUUID()}`;
