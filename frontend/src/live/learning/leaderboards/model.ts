import { LiveApiError } from "../../http";
import { validId } from "../../papers/model";
import type { StudentLeaderboards, TeacherLeaderboards } from "./types";

function invalid(message: string): never {
  throw new LiveApiError(200, "INVALID_RESPONSE", message);
}
const percent = (value: unknown): value is number | null =>
  value === null || (typeof value === "number" && Number.isFinite(value));

export function assertTeacherLeaderboards(value: unknown): asserts value is TeacherLeaderboards {
  if (!value || typeof value !== "object") invalid("学生榜单数据不完整，请重新读取核对。");
  const body = value as TeacherLeaderboards;
  if (
    !body.scope ||
    !Array.isArray(body.excellence) ||
    !Array.isArray(body.progress) ||
    !Array.isArray(body.decline) ||
    !Array.isArray(body.lagging)
  ) {
    invalid("学生榜单数据不完整，请重新读取核对。");
  }
  for (const row of [...body.excellence, ...body.progress, ...body.decline, ...body.lagging]) {
    if (!validId(row.studentId) || typeof row.studentName !== "string" || !percent(row.avgScoreRate)) {
      invalid("学生榜单数据不完整，请重新读取核对。");
    }
  }
}

export function assertStudentLeaderboards(value: unknown): asserts value is StudentLeaderboards {
  if (!value || typeof value !== "object") invalid("班级榜单数据不完整，请重新读取核对。");
  const body = value as StudentLeaderboards & { decline?: unknown; lagging?: unknown };
  if ("decline" in body) invalid("班级榜单返回了不应公开的退步数据。");
  if ("lagging" in body) invalid("班级榜单返回了不应公开的后进数据。");
  if (!Array.isArray(body.excellence) || !Array.isArray(body.progress) || !body.mySummary) {
    invalid("班级榜单数据不完整，请重新读取核对。");
  }
  for (const row of [...body.excellence, ...body.progress]) {
    if (!validId(row.studentId) || typeof row.studentName !== "string" || typeof row.isSelf !== "boolean") {
      invalid("班级榜单数据不完整，请重新读取核对。");
    }
    if ("studentNo" in row) invalid("班级榜单返回了不应公开的学号。");
  }
}
