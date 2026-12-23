import type { LocationQuery } from "vue-router";
import { canonicalAnalysisPath } from "./analysis-return";
import { paperTitleParam } from "../learning/students/location";
import { validTeacherReturnTo } from "../navigation/return-to";
import { validId } from "../papers/model";
import { timeToken } from "../tasks/model";
import { compareInstants } from "../tasks/timing";
import { isPerformanceView } from "../learning/students/knowledge-performance";

const keys = ["subject", "from", "to", "page", "pageSize", "knowledgeView", "knowledgePage", "knowledgeNode", "taskId", "answerId", "paperReturn", "paperTitle", "returnTo"] as const;

/** A fixed student-analysis position in the current task, never a general URL. */
export function studentAnalysisReturnPath(taskId: string, query: LocationQuery): string | null {
  const value = query.studentAnalysisReturn;
  if (!validId(taskId) || typeof value !== "string" || value.length > 2048) return null;
  const match = /^\/live\/teacher\/learning\/students\/([0-9a-f-]+)(?:\?|$)/i.exec(value);
  if (!match || !validId(match[1])) return null;
  const path = `/live/teacher/learning/students/${match[1]}`;
  let parsed: URL;
  try { parsed = new URL(value, "http://student-analysis.invalid"); } catch { return null; }
  if (parsed.origin !== "http://student-analysis.invalid" || parsed.pathname !== path || parsed.hash) return null;
  const params = parsed.searchParams;
  if ([...params.keys()].some(key => !keys.includes(key as typeof keys[number])) || keys.some(key => params.getAll(key).length > 1)) return null;
  const subject = params.get("subject"), from = params.get("from"), to = params.get("to");
  if (!subject || subject !== subject.trim() || Array.from(subject).length > 64 || !timeToken(from) || !timeToken(to) || compareInstants(from, to)! >= 0) return null;
  if (!validId(params.get("taskId")) || params.get("taskId")!.toLowerCase() !== taskId.toLowerCase()) return null;
  if (params.has("answerId") && !validId(params.get("answerId"))) return null;
  if (params.has("knowledgeNode") && !validId(params.get("knowledgeNode"))) return null;
  if (params.has("knowledgeView") && !isPerformanceView(params.get("knowledgeView"))) return null;
  if (params.has("paperReturn") && !canonicalAnalysisPath(params.get("paperReturn")!)) return null;
  if (params.has("paperTitle") && paperTitleParam(params.get("paperTitle")) !== params.get("paperTitle")) return null;
  if (params.has("returnTo") && !validTeacherReturnTo(params.get("returnTo"))) return null;
  for (const key of ["page", "pageSize", "knowledgePage"] as const) {
    const item = params.get(key);
    if (item !== null && (!/^[1-9]\d*$/.test(item) || !Number.isSafeInteger(Number(item)) || Number(item) > (key === "pageSize" ? 100 : 2147483647))) return null;
  }
  const clean = new URLSearchParams();
  for (const key of keys) {
    const item = params.get(key);
    if (item === null) continue;
    clean.set(key, key === "paperReturn" ? canonicalAnalysisPath(item)! : item);
  }
  return `${path}?${clean}`;
}
