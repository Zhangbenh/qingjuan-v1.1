export interface LeaderboardScore {
  taskId: string;
  title: string;
  publishedAt: string;
  scoreRate: number | null;
}

export interface TeacherLeaderboardItem {
  rank: number;
  studentId: string;
  studentName: string;
  studentNo: string;
  classId: string;
  className: string;
  avgScoreRate: number | null;
  latestScoreRate: number | null;
  previousAvgScoreRate: number | null;
  delta: number | null;
  gradedCount: number;
  recentScores: LeaderboardScore[];
}

export interface TeacherLeaderboards {
  asOf: string;
  rule: string;
  scope: {
    scope: "class" | "grade";
    classId: string | null;
    className: string | null;
    gradeLevel: number | null;
    subject: string | null;
    days: number;
    limit: number;
    label: string;
  };
  options: {
    subjects: string[];
    classes: { classId: string; name: string; schoolYear: string; gradeLevel: number; status: string }[];
    grades: number[];
  };
  excellence: TeacherLeaderboardItem[];
  progress: TeacherLeaderboardItem[];
  decline: TeacherLeaderboardItem[];
  lagging: TeacherLeaderboardItem[];
}

export interface StudentLeaderboardItem {
  rank: number;
  studentId: string;
  studentName: string;
  avgScoreRate: number | null;
  latestScoreRate: number | null;
  delta: number | null;
  gradedCount: number;
  recentScores: LeaderboardScore[];
  isSelf: boolean;
}

export interface StudentLeaderboards {
  asOf: string;
  className: string | null;
  rule: string;
  excellence: StudentLeaderboardItem[];
  progress: StudentLeaderboardItem[];
  mySummary: {
    avgScoreRate: number | null;
    latestScoreRate: number | null;
    delta: number | null;
    gradedCount: number;
    recentScores: LeaderboardScore[];
    excellenceRank: number | null;
    progressRank: number | null;
    gentleReminder: { title: string; message: string } | null;
  };
}

export interface TeacherLeaderboardQuery {
  subject: string;
  scope: "class" | "grade";
  classId: string;
  gradeLevel: number;
  days: "30" | "90" | "all";
}
