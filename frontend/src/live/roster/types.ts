import type { ClassSummary } from "../types";
export interface ClassDetail extends ClassSummary { createdAt: string; managedByName: string }
export interface ClassCreate { name: string; schoolYear: string; gradeLevel: number; classNumber: number }
export interface Page<T> { items: T[]; page: number; pageSize: number; total: number }
export interface StudentBasic { id: string; name: string; identityNumber: string; status: "active" | "disabled"; classId: string; canManage: boolean; canResetPassword?: boolean; loginName?: string }
export interface StudentReadOnly extends StudentBasic { canManage: false }
export interface StudentDetail extends StudentBasic { canManage: boolean; loginName: string; membershipId: string; joinedAt: string; updatedAt: string }
export type StudentRead = StudentReadOnly | StudentDetail;
export interface StudentCreate { name: string; loginName: string; identityNumber: string; initialPassword: string }
export interface StudentUpdate { name?: string; loginName?: string; identityNumber?: string; status?: "active" | "disabled"; expectedUpdatedAt: string }
export interface TeacherCandidate { id: string; name: string }
export interface TeacherInput { teacherId: string; subject: string }
export interface TeacherAssignment extends TeacherInput { membershipId: string; name: string; joinedAt: string }
export interface TeachersResult { classId: string; teachers: TeacherAssignment[]; classUpdatedAt: string; canManage: boolean }
export interface MembershipResult {
  studentId: string; previousMembershipId: string | null; endedAt: string | null;
  currentClassId: string | null; currentMembershipId: string | null;
  sourceClassUpdatedAt: string; targetClassUpdatedAt: string | null; replayed: boolean;
}
