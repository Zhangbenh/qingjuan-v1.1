/** The real-service boundary. These fields follow A01–A04 and A20 in openapi.json. */
export interface LiveUser {
  id: string;
  name: string;
  loginName: string;
  role: "teacher" | "student";
  isAdmin?: boolean;
  identityNumber: string | null;
  status: "active";
  updatedAt: string;
  currentClass: { id: string; name: string; schoolYear: string; gradeLevel: number } | null;
}
export interface LiveSessionInfo {
  authenticatedAt: string;
  lastSeenAt: string;
  idleExpiresAt: string;
  absoluteExpiresAt: string;
}
export type AuthState = {
  csrfToken: string;
  serverTime: string;
} & (
  | { authenticated: true; user: LiveUser; session: LiveSessionInfo }
  | { authenticated: false; user: null; session: null }
);
export interface ClassSummary {
  id: string;
  name: string;
  schoolYear: string;
  gradeLevel: number;
  classNumber: number;
  managedBy: string;
  status: "active" | "archived";
  studentCount: number;
  eligibleStudentCount: number;
  updatedAt: string;
  allowedActions: ("read" | "edit" | "archive" | "manageRoster" | "manageTeachers" | "publish" | "resetStudentPassword")[];
}
export interface ClassFilters {
  page: number;
  pageSize: number;
  keyword: string;
  schoolYear?: string;
  gradeLevel?: number;
  status: "active" | "archived" | "all";
  scope: "visible" | "managed" | "teaching";
}
export interface ClassPage {
  items: ClassSummary[];
  page: number;
  pageSize: number;
  total: number;
}
export interface ErrorBody {
  error: {
    code: string;
    message: string;
    fieldErrors?: { field: string; code: string; message: string }[];
    retryAfterSeconds?: number;
    currentUpdatedAt?: string;
  };
  traceId: string;
}
