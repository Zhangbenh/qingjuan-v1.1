import { validSchoolYear } from "../class-filters";
import type { ClassSummary } from "../types";
export const charLength = (value: string) => Array.from(value).length;
export function validateClass(value: { name: string; schoolYear: string; gradeLevel: number; classNumber: number }) {
  if (!value.name.trim() || charLength(value.name.trim()) > 80) return "班级名称须为1–80个字符。";
  if (!validSchoolYear(value.schoolYear)) return "请填写连续学年，例如2026-2027。";
  if (!Number.isInteger(value.gradeLevel) || value.gradeLevel < 1 || value.gradeLevel > 12) return "年级须为1–12。";
  if (!Number.isInteger(value.classNumber) || value.classNumber < 1 || value.classNumber > 99) return "班号须为1–99。";
  return "";
}
export function validateStudent(value: { name: string; loginName: string; identityNumber: string }) {
  if (!value.name.trim() || charLength(value.name.trim()) > 80) return "姓名须为1–80个字符。";
  if (!/^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$/.test(value.loginName)) return "登录名须为3–64位字母、数字、下划线、点或短横线，并以字母或数字开头；不能有首尾空格。";
  if (!value.identityNumber.trim() || charLength(value.identityNumber.trim()) > 32) return "学号须为1–32个字符，前导零会保留。";
  return "";
}
export function validatePassword(password: string, confirmation: string) {
  if (charLength(password) < 15 || charLength(password) > 128) return "密码须为15–128个字符，空格会按原文保留。";
  if (password !== confirmation) return "两次输入的密码不一致。";
  return "";
}
export function validateMoveTarget(source: Pick<ClassSummary, "id" | "schoolYear">, target: ClassSummary | undefined, year: string, mode: string, teacherId: string | undefined) {
  if (!validSchoolYear(year) || (mode === "transfer" && year !== source.schoolYear) || (mode === "join" && year <= source.schoolYear)) return "转班须同学年，续班的目标学年须更晚。";
  if (!target || target.id === source.id || target.schoolYear !== year || target.managedBy !== teacherId || target.status !== "active") return "请查询并选择符合目标学年的班级。";
  return "";
}
