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
  returnTo?: string;
}

export type CommonPaperRule = "all-classes-with-data" | "at-least-two" | "none";

export interface GradeClassRef {
  classId: string;
  className: string;
  classNumber: number;
  canViewClassAnalysis: boolean;
  activeStudentCount: number;
}

export interface GradeClassComparison extends GradeClassRef {
  gradedTaskCount: number;
  submissionRate: number | null;
  averageScoreRate: number | null;
  highScoreRate: number | null;
  attentionCount: number;
  deltaFromGrade: number | null;
  scoreBands: ScoreBand[];
}

export interface GradeTask {
  taskId: string;
  title: string;
  paperId: string;
  paperTitle: string;
  publishedAt: string;
  classCount: number;
  gradedClassCount: number;
  averageScoreRate: number | null;
  submissionRate: number | null;
  gradedCount: number;
  assignedCount: number;
}

export interface GradeAnalysis {
  options: { schoolYears: string[]; gradesByYear: Record<string, number[]> };
  scope: { schoolYear: string; gradeLevel: number; subject: string; from: string; to: string; commonPapersOnly: boolean };
  asOf: string;
  coverage: {
    summary: string;
    classes: GradeClassRef[];
    taskCount: number;
    gradedTaskCount: number;
    paperCount: number;
    commonPaperCount: number | null;
    commonPaperRule: CommonPaperRule | null;
    classesWithData: number | null;
    gradedSubmissionCount: number;
    assigned: number;
    submitted: number;
    averageSubmissionRate: number | null;
    averageScoreRate: number | null;
    scoreBands: ScoreBand[];
  };
  knowledgeCoverage: ClassAnalysis["knowledgeCoverage"];
  knowledge: CohortKnowledgeNode[];
  classes: GradeClassComparison[];
  tasks: GradeTask[];
}

export interface GradeAnalysisLocation {
  schoolYear: string;
  gradeLevel: number;
  subject: string;
  from: string;
  to: string;
  commonPapersOnly: boolean;
  knowledgeView: KnowledgeView;
}
