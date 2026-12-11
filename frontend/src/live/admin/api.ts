import { useLiveSession } from "../session";

export interface TeachingClass { id: string; name: string }
export interface AttentionTask { taskId: string; title: string; uncollected: boolean; ungradedAttempts: number }
export interface TeacherAccount {
  id: string;
  name: string;
  loginName: string;
  status: "active" | "disabled";
  isAdmin: boolean;
  updatedAt: string;
  teachingClassCount: number;
  openTaskCount: number;
  ungradedAttemptCount: number;
  teachingClasses: TeachingClass[];
  attentionTasks: AttentionTask[];
}
export interface TeacherPage { items: TeacherAccount[]; page: number; pageSize: number; total: number }
export interface AuditEntry {
  id: string;
  actorId: string;
  actorName: string;
  action: string;
  targetType: string;
  targetId: string | null;
  detail: Record<string, unknown>;
  createdAt: string;
}
export interface AuditPage { items: AuditEntry[]; page: number; pageSize: number; total: number }

function query(values: object) {
  const params = new URLSearchParams();
  Object.entries(values).forEach(([key, value]) => { if (value !== undefined && value !== "") params.set(key, String(value)); });
  return params.toString();
}

export function useAdminApi() {
  const session = useLiveSession();
  const read = <T>(path: string, signal?: AbortSignal) => session.authorizedRequest<T>(path, { signal });
  const write = <T>(path: string, method: "POST" | "PATCH", body: unknown) => session.authorizedRequest<T>(path, { method, body });
  return {
    listTeachers: (filters: { page: number; pageSize: number; keyword: string; status: string }, signal?: AbortSignal) =>
      read<TeacherPage>(`/admin/teachers?${query(filters)}`, signal),
    createTeacher: (body: { name: string; loginName: string; initialPassword: string; isAdmin: boolean }) =>
      write<TeacherAccount>("/admin/teachers", "POST", body),
    updateTeacher: (id: string, body: { name?: string; status?: "active" | "disabled"; isAdmin?: boolean; expectedUpdatedAt: string }) =>
      write<TeacherAccount>(`/admin/teachers/${encodeURIComponent(id)}`, "PATCH", body),
    resetPassword: (id: string, newPassword: string) =>
      write<{ teacherId: string; passwordChanged: true; sessionsRevoked: true }>(`/admin/teachers/${encodeURIComponent(id)}/reset-password`, "POST", { newPassword }),
    auditLog: (filters: { page: number; pageSize: number }, signal?: AbortSignal) =>
      read<AuditPage>(`/admin/audit-log?${query(filters)}`, signal),
  };
}
