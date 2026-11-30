import type { LocationQuery } from "vue-router";
import { validId } from "../papers/model";

const keys = ["view", "matrixDisplay", "classId", "page", "pageSize", "questionPage", "answerId", "detailPage"] as const;

// Only a position in this task's analysis can survive grading navigation.
// It is never a general return URL and cannot carry answer or scoring input.
export function analysisReturnPath(taskId: string, query: LocationQuery): string | null {
  const value = query.analysisReturn;
  if (!validId(taskId) || typeof value !== "string" || value.length > 2048) return null;
  const path = `/live/teacher/tasks/${taskId}/analysis`;
  if (value !== path && !value.startsWith(`${path}?`)) return null;
  let parsed: URL;
  try { parsed = new URL(value, "http://analysis.invalid"); } catch { return null; }
  if (parsed.origin !== "http://analysis.invalid" || parsed.pathname !== path || parsed.hash) return null;
  const params = parsed.searchParams;
  if ([...params.keys()].some(key => !keys.includes(key as typeof keys[number])) || keys.some(key => params.getAll(key).length > 1)) return null;
  if (params.has("detailPage") && (params.get("matrixDisplay") !== "table" || !validId(params.get("answerId")))) return null;
  for (const key of keys) {
    const item = params.get(key);
    if (item === null) continue;
    if (key === "view") { if (item !== "overview" && item !== "matrix") return null; }
    else if (key === "matrixDisplay") { if (item !== "table") return null; }
    else if (key === "classId" || key === "answerId") { if (!validId(item)) return null; }
    else if (!/^[1-9]\d*$/.test(item) || !Number.isSafeInteger(Number(item)) || Number(item) > (key === "pageSize" ? 100 : key === "questionPage" ? 50 : 2147483647)) return null;
  }
  const clean = new URLSearchParams();
  for (const key of keys) { const item = params.get(key); if (item !== null) clean.set(key, item); }
  return `${path}${clean.size ? `?${clean}` : ""}`;
}
