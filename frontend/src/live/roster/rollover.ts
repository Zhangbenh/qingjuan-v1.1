import { LiveApiError, liveErrorMessage } from "../http";

export interface RolloverSummary {
  promotedClasses: number;
  graduatedClasses: number;
  createdClasses: number;
  reusedClasses: number;
  archivedClasses: number;
  movingStudents: number;
  membershipsEnded: number;
  accountsDisabled: number;
  skipped: number;
}

export interface RolloverPromotion {
  sourceClassId: string;
  sourceName: string;
  sourceGradeLevel: number;
  sourceClassNumber: number;
  schoolYear: string;
  studentCount: number;
  movingCount: number;
  targetClassId: string | null;
  targetName: string;
  targetGradeLevel: number;
  targetClassNumber: number;
  targetYear: string | null;
  targetAction: "create" | "reuse" | "blocked";
}

export interface RolloverGraduation {
  sourceClassId: string;
  sourceName: string;
  gradeLevel: number;
  classNumber: number;
  schoolYear: string;
  studentCount: number;
  disableCount: number;
}

export interface RolloverOpenTask {
  taskId: string;
  title: string;
  unsubmittedCount: number;
}

export interface RolloverTaskWarning {
  classId: string;
  className: string;
  gradeLevel: number;
  kind: "open_tasks" | "graduate_open_tasks" | string;
  openTaskCount: number;
  message: string;
  tasks: RolloverOpenTask[];
}

export interface RolloverException {
  kind: "odd_class" | "already_left" | "disabled_student" | "already_in_target" | string;
  classId: string;
  className: string;
  studentId: string | null;
  studentName: string | null;
  reason: string;
}

export interface RolloverPreview {
  sourceYear: string | null;
  targetYear: string | null;
  previewToken: string;
  nothingChanged: true;
  ambiguous: boolean;
  note: string;
  promotions: RolloverPromotion[];
  graduations: RolloverGraduation[];
  exceptions: RolloverException[];
  blocking: boolean;
  blockingReasons: string[];
  taskWarnings: RolloverTaskWarning[];
  summary: RolloverSummary;
  confirmAllowed: boolean;
  confirmBlockReason: string | null;
}

export interface RolloverResult {
  operationId: string;
  sourceYear: string | null;
  targetYear: string | null;
  summary: RolloverSummary;
  nothingChanged: false;
}

export interface RolloverUndo {
  allowed: boolean;
  reason: string | null;
}

export interface RolloverOperation {
  id: string;
  createdAt: string;
  actorId: string;
  actorName: string;
  sourceYear: string | null;
  targetYear: string | null;
  summary: RolloverSummary;
  status: "applied" | "undone";
  undo: RolloverUndo;
}

export interface RolloverOperationPage {
  items: RolloverOperation[];
  page: number;
  pageSize: number;
  total: number;
}

export interface RolloverUndoResult {
  operationId: string;
  undoOperationId: string;
  sourceYear: string | null;
  targetYear: string | null;
  summary: RolloverSummary;
}

export function targetActionLabel(action: RolloverPromotion["targetAction"]): string {
  if (action === "create") return "新建";
  if (action === "reuse") return "沿用已有班级";
  return "不能沿用";
}

export function canConfirmRollover(preview: RolloverPreview): boolean {
  return preview.confirmAllowed && !preview.blocking && preview.summary.promotedClasses + preview.summary.graduatedClasses > 0;
}

export function confirmRolloverText(preview: RolloverPreview): string {
  const summary = preview.summary;
  const source = preview.sourceYear ?? "来源学年";
  const target = preview.targetYear ?? "目标学年";
  return `确认把 ${source} 升到 ${target}？将升年级 ${summary.promotedClasses} 个班、毕业 ${summary.graduatedClasses} 个班，移动 ${summary.movingStudents} 名学生，停用 ${summary.accountsDisabled} 个毕业账号，归档 ${summary.archivedClasses} 个原班。确认前尚未写入任何数据。`;
}

export function rolloverResultText(result: RolloverResult): string {
  const summary = result.summary;
  return `已完成 ${result.sourceYear ?? ""} 到 ${result.targetYear ?? ""} 的升年级：升年级 ${summary.promotedClasses} 个班，毕业 ${summary.graduatedClasses} 个班，移动 ${summary.movingStudents} 名学生，停用 ${summary.accountsDisabled} 个毕业账号。`;
}

export function undoButtonState(operation: RolloverOperation): { enabled: boolean; reason: string } {
  if (operation.undo.allowed && operation.status === "applied") return { enabled: true, reason: "" };
  return { enabled: false, reason: operation.undo.reason || (operation.status === "undone" ? "已经撤回。" : "当前不能撤回。") };
}

export function operationSummary(operation: Pick<RolloverOperation, "sourceYear" | "targetYear" | "summary" | "status">): string {
  const summary = operation.summary;
  const status = operation.status === "undone" ? "已撤回" : "已执行";
  return `${operation.sourceYear ?? "—"} → ${operation.targetYear ?? "—"}，升年级 ${summary.promotedClasses} 个班，毕业 ${summary.graduatedClasses} 个班，移动 ${summary.movingStudents} 人，停用 ${summary.accountsDisabled} 个账号（${status}）`;
}

export function rolloverErrorMessage(error: unknown): string {
  if (error instanceof LiveApiError && error.fieldErrors?.length) return error.fieldErrors.map((item) => item.message).join("；");
  return liveErrorMessage(error);
}
