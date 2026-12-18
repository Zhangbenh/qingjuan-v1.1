export type KnowledgeView = "unit" | "lesson" | "point";
export type StudentFlag = "attention" | "low-average" | "missing" | "declining";
export type WeaknessKind = "grade-wide" | "class-specific" | "stable";

export interface ScoreBand {
  label: string;
  lowerRate: number;
  upperRate: number;
  upperInclusive: boolean;
  count: number;
}

export interface CohortKnowledgeNode {
  nodeId: string;
  nodeType: "book" | "unit" | "lesson" | "point";
  parentId: string | null;
  name: string;
  sortOrder: number;
  scoreSum: number;
  fullScoreSum: number;
  rate: number;
  answerCount: number;
  taskCount: number;
  studentCount: number;
  weakness?: WeaknessKind;
  classRates?: ClassKnowledgeRate[];
}

export interface ClassKnowledgeRate {
  classId: string;
  className: string;
  rate: number | null;
  answerCount: number;
  studentCount: number;
}

export interface ClassTask {
  taskId: string;
  title: string;
  paperId: string;
  paperTitle: string;
  publishedAt: string;
  averageScoreRate: number | null;
  submissionRate: number | null;
  gradedCount: number;
  submittedCount: number;
  assignedCount: number;
}

export interface ClassStudent {
  studentId: string;
  name: string;
  number: string;
  averageScoreRate: number | null;
  gradedTaskCount: number;
  assignedCount: number;
  submittedCount: number;
  pendingCount: number;
  unsubmittedCount: number;
  delta: number | null;
  flags: StudentFlag[];
}

export interface PointQuestion {
  paperItemId: string;
  order: number;
  stem: string;
  rate: number | null;
  answerCount: number;
  missCount: number;
}

export interface PointStudent {
  studentId: string;
  name: string;
  number: string;
  rate: number | null;
  answerCount: number;
}

export interface ClassAnalysis {
  classroom: {
    classId: string;
    name: string;
    schoolYear: string;
    gradeLevel: number;
    classNumber: number;
    status: "active" | "archived";
    studentCount: number;
  };
  scope: { classId: string; subject: string; from: string; to: string };
  asOf: string;
  coverage: {
    taskCount: number;
    assigned: number;
    submitted: number;
    pending: number;
    graded: number;
    averageSubmissionRate: number | null;
    averageScoreRate: number | null;
    scoreBands: ScoreBand[];
    ungradedStudentCount: number;
  };
  knowledgeCoverage: {
    gradedAnswers: number;
    classifiedAnswers: number;
    unclassifiedAnswers: number;
    unclassifiedTasks: number;
  };
  knowledge: CohortKnowledgeNode[];
  knowledgeDetail: { pointId: string; questions: PointQuestion[]; students: PointStudent[] } | null;
  students: ClassStudent[];
  tasks: ClassTask[];
}

export interface ClassAnalysisLocation {
  classId: string;
  subject: string;
  from: string;
  to: string;
  knowledgeView: KnowledgeView;
  includeArchived: boolean;
  pointId?: string;
}
