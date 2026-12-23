import type { LocationQuery } from "vue-router";
import { validTeacherReturnTo } from "../navigation/return-to";
import { validId } from "../papers/model";

const keys = ["view", "matrixDisplay", "classId", "page", "pageSize", "questionPage", "answerId", "detailPage", "scoreSort", "detailSort", "questionSort", "taskStudentId", "paperItemId", "returnTo"] as const;

function cleanAnalysisSearch(params: URLSearchParams): URLSearchParams | null {
  if ([...params.keys()].some(key => !keys.includes(key as typeof keys[number])) || keys.some(key => params.getAll(key).length > 1)) return null;
  if (params.has("detailPage") && (params.get("matrixDisplay") !== "table" || !validId(params.get("answerId")))) return null;
  if (params.has("taskStudentId") || params.has("paperItemId")) {
    const sort = params.get(params.has("detailPage") ? "detailSort" : "scoreSort");
    if ((sort !== "score_asc" && sort !== "score_desc") || !validId(params.get("answerId"))
        || !validId(params.get("taskStudentId")) || !validId(params.get("paperItemId"))) return null;
  }
  for (const key of keys) {
    const item = params.get(key);
    if (item === null) continue;
    if (key === "view") { if (item !== "overview" && item !== "matrix") return null; }
    else if (key === "matrixDisplay") { if (item !== "table") return null; }
    else if (key === "scoreSort" || key === "detailSort") { if (!["number", "score_asc", "score_desc"].includes(item)) return null; }
    else if (key === "questionSort") { if (!["paper", "rate_asc", "rate_desc"].includes(item)) return null; }
    else if (key === "classId" || key === "answerId" || key === "taskStudentId" || key === "paperItemId") { if (!validId(item)) return null; }
    else if (key === "returnTo") { if (!validTeacherReturnTo(item)) return null; }
    else if (!/^[1-9]\d*$/.test(item) || !Number.isSafeInteger(Number(item)) || Number(item) > (key === "pageSize" ? 100 : key === "questionPage" ? 50 : 2147483647)) return null;
  }
  const clean = new URLSearchParams();
  for (const key of keys) { const item = params.get(key); if (item !== null) clean.set(key, item); }
  return clean;
}

/** A same-origin analysis location, never a general URL. */
export function canonicalAnalysisPath(value: string): string | null {
  if (value.length > 2048) return null;
  let parsed: URL;
  try { parsed = new URL(value, "http://analysis.invalid"); } catch { return null; }
  const taskMatch = /^\/live\/teacher\/tasks\/([^/]+)\/analysis$/.exec(parsed.pathname);
  if (parsed.origin !== "http://analysis.invalid" || parsed.hash || !taskMatch || !validId(taskMatch[1])) return null;
  const clean = cleanAnalysisSearch(parsed.searchParams);
  if (!clean) return null;
  const path = `/live/teacher/tasks/${taskMatch[1]}/analysis`;
  return `${path}${clean.size ? `?${clean}` : ""}`;
}

// Only a position in this task's analysis can survive grading navigation.
// It is never a general return URL and cannot carry answer or scoring input.
export function analysisReturnPath(taskId: string, query: LocationQuery): string | null {
  const value = query.analysisReturn;
  if (!validId(taskId) || typeof value !== "string" || value.length > 2048) return null;
  const path = `/live/teacher/tasks/${taskId}/analysis`;
  if (value !== path && !value.startsWith(`${path}?`)) return null;
  const canonical = canonicalAnalysisPath(value);
  if (!canonical || (canonical !== path && !canonical.startsWith(`${path}?`))) return null;
  return canonical;
}
