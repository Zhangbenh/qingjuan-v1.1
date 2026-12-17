import { useLiveSession } from "../session";
import type { ClassFilters, ClassPage } from "../types";
import type { ClassCreate, ClassDetail, Page, StudentBasic, StudentRead, StudentCreate, StudentUpdate, StudentDetail, TeachersResult, TeacherCandidate, TeacherInput, MembershipResult } from "./types";
import type { RolloverOperationPage, RolloverPreview, RolloverResult, RolloverUndoResult } from "./rollover";
import type { RolloverReminder } from "./reminder";
function query(values: object) {
  const params = new URLSearchParams();
  Object.entries(values).forEach(([key, value]) => { if (value !== undefined && value !== "") params.set(key, String(value)); });
  return params.toString();
}
export function useRosterApi() {
  const session = useLiveSession();
  const read = <T>(path: string, signal?: AbortSignal) => session.authorizedRequest<T>(path, { signal });
  const write = <T>(path: string, method: "POST" | "PUT" | "PATCH", body: unknown) => session.authorizedRequest<T>(path, { method, body });
  const base = (id: string) => `/teacher/classes/${encodeURIComponent(id)}`;
  const studentPath = (id: string, studentId: string) => `${base(id)}/students/${encodeURIComponent(studentId)}`;
  return {
    listClasses: (filters: Partial<ClassFilters>, signal?: AbortSignal) => read<ClassPage>(`/teacher/classes?${query(filters)}`, signal),
    getClass: (id: string, signal?: AbortSignal) => read<ClassDetail>(base(id), signal),
    createClass: (body: ClassCreate) => write<ClassDetail>("/teacher/classes", "POST", body),
    renameClass: (id: string, name: string, expectedUpdatedAt: string) => write<ClassDetail>(base(id), "PATCH", { name, expectedUpdatedAt }),
    archiveClass: (id: string, expectedUpdatedAt: string) => write<ClassDetail>(`${base(id)}/status`, "PATCH", { status: "archived", expectedUpdatedAt }),
    listStudents: (id: string, filters: { page: number; pageSize: number; keyword: string; status: "active" | "disabled" | "all" }, signal?: AbortSignal) => read<Page<StudentBasic>>(`${base(id)}/students?${query(filters)}`, signal),
    getStudent: (id: string, studentId: string, signal?: AbortSignal) => read<StudentRead>(studentPath(id, studentId), signal),
    createStudent: (id: string, body: StudentCreate) => write<StudentDetail>(`${base(id)}/students`, "POST", body),
    updateStudent: (id: string, studentId: string, body: StudentUpdate) => write<StudentDetail>(studentPath(id, studentId), "PATCH", body),
    resetPassword: (id: string, studentId: string, newPassword: string) => write<{ studentId: string; passwordChanged: true; sessionsRevoked: true }>(`${studentPath(id, studentId)}/reset-password`, "POST", { newPassword }),
    transfer: (id: string, studentId: string, sourceMembershipId: string, targetClassId: string) => write<MembershipResult>(`${studentPath(id, studentId)}/transfer`, "POST", { sourceMembershipId, targetClassId }),
    continueStudent: (targetClassId: string, studentId: string, sourceMembershipId: string) => write<MembershipResult>(`${base(targetClassId)}/students/join`, "POST", { studentId, sourceMembershipId }),
    leave: (id: string, studentId: string, sourceMembershipId: string) => write<MembershipResult>(`${studentPath(id, studentId)}/leave`, "POST", { sourceMembershipId }),
    getTeachers: (id: string, signal?: AbortSignal) => read<TeachersResult>(`${base(id)}/teachers`, signal),
    candidates: (id: string, filters: { page: number; pageSize: number; keyword: string }, signal?: AbortSignal) => read<Page<TeacherCandidate>>(`${base(id)}/teacher-candidates?${query(filters)}`, signal),
    saveTeachers: (id: string, teachers: TeacherInput[], expectedUpdatedAt: string) => write<TeachersResult>(`${base(id)}/teachers`, "PUT", { teachers, expectedUpdatedAt }),
    rolloverReminder: (signal?: AbortSignal) => read<RolloverReminder>("/teacher/classes/rollover/reminder", signal),
    previewRollover: (signal?: AbortSignal) => read<RolloverPreview>("/teacher/classes/rollover/preview", signal),
    confirmRollover: (previewToken: string) => write<RolloverResult>("/teacher/classes/rollover", "POST", { previewToken }),
    listRolloverOperations: (filters: { page: number; pageSize: number }, signal?: AbortSignal) => read<RolloverOperationPage>(`/teacher/classes/rollover/operations?${query(filters)}`, signal),
    undoRollover: (operationId: string) => session.authorizedRequest<RolloverUndoResult>(`/teacher/classes/rollover/operations/${encodeURIComponent(operationId)}/undo`, { method: "POST" }),
  };
}
