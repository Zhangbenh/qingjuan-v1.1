import type { LocationQuery, RouteLocationRaw, RouteParamsRawGeneric } from "vue-router";

export const RETURN_TO_MAX_LENGTH = 2048;
const unsafe = /[\\\u0000-\u001f\u007f]/;

export interface ReturnLink {
  to: string;
  label: string;
}

export interface ReturnToTarget {
  path: string;
  query: Record<string, string>;
  hash?: string;
  name?: string;
  params?: RouteParamsRawGeneric;
}

function queryText(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function pathnameOf(value: string): string {
  const question = value.indexOf("?");
  return question < 0 ? value : value.slice(0, question);
}

/** Accept only an internal teacher path that is safe to navigate back to. */
export function validTeacherReturnTo(value: unknown, currentPath?: string): string | null {
  if (typeof value !== "string" || !value || value.length > RETURN_TO_MAX_LENGTH) return null;
  if (unsafe.test(value) || value.includes("#") || value.includes("://") || value.startsWith("//")) return null;
  if (!value.startsWith("/live/teacher/") && value !== "/live/teacher") return null;
  let parsed: URL;
  try { parsed = new URL(value, "http://return-to.invalid"); } catch { return null; }
  if (parsed.origin !== "http://return-to.invalid" || parsed.hash || parsed.username || parsed.password) return null;
  if (parsed.pathname !== "/live/teacher" && !parsed.pathname.startsWith("/live/teacher/")) return null;
  if ([...parsed.searchParams.keys()].some((key) => parsed.searchParams.getAll(key).length > 1)) return null;
  const current = currentPath ? pathnameOf(currentPath) : "";
  if (current && parsed.pathname === current) return null;
  return value;
}

export function returnToLabel(path: string): string {
  const pathname = pathnameOf(path);
  if (pathname === "/live/teacher/learning/leaderboards" || pathname.startsWith("/live/teacher/learning/leaderboards/")) return "← 返回学生榜单";
  if (pathname === "/live/teacher/learning/classes" || pathname.startsWith("/live/teacher/learning/classes/")) return "← 返回班级分析";
  if (pathname === "/live/teacher/learning/grades" || pathname.startsWith("/live/teacher/learning/grades/")) return "← 返回年级分析";
  if (pathname === "/live/teacher/learning/students") return "← 返回学生选择";
  if (pathname.startsWith("/live/teacher/learning/students/")) return "← 返回学生分析";
  if (pathname === "/live/teacher/learning/tasks" || pathname.startsWith("/live/teacher/learning/tasks/")) return "← 返回任务选择";
  if (pathname.endsWith("/collection")) return "← 返回收卷名单";
  if (pathname.endsWith("/overview")) return "← 返回任务概览";
  if (pathname.endsWith("/grading")) return "← 返回教师阅卷";
  if (pathname.endsWith("/analysis") && pathname.startsWith("/live/teacher/tasks/")) return "← 返回试卷分析";
  if (pathname === "/live/teacher/tasks") return "← 全部试卷任务";
  if (pathname === "/live/teacher/tasks/new") return "← 返回发布任务";
  if (pathname.startsWith("/live/teacher/papers/") && pathname.endsWith("/edit")) return "← 返回试卷编排";
  if (pathname === "/live/teacher/papers" || pathname.startsWith("/live/teacher/papers/")) return "← 我的试卷";
  if (pathname === "/live/teacher/workbench" || pathname === "/live/teacher") return "← 返回工作台";
  if (pathname === "/live/teacher/classes" || pathname.startsWith("/live/teacher/classes/")) return "← 班级";
  if (pathname === "/live/teacher/questions/imports" || pathname.startsWith("/live/teacher/questions/imports/")) return "← 导入批次";
  return "← 返回";
}

export function resolveReturnTo(query: LocationQuery | Record<string, unknown>, fallback: ReturnLink, currentPath?: string): ReturnLink {
  const resolved = validTeacherReturnTo(queryText(query.returnTo), currentPath);
  if (!resolved) return fallback;
  return { to: resolved, label: returnToLabel(resolved) };
}

function asQuery(value: unknown): Record<string, string> {
  if (!value || typeof value !== "object" || Array.isArray(value)) return {};
  return Object.fromEntries(Object.entries(value as Record<string, unknown>).flatMap(([key, item]) => {
    if (item === undefined || item === null || item === "") return [];
    if (Array.isArray(item)) return item[0] == null || item[0] === "" ? [] : [[key, String(item[0])]];
    return [[key, String(item)]];
  }));
}

/** Attach the caller's current fullPath so the destination can return with filters intact. */
export function withReturnTo(target: RouteLocationRaw, route: { fullPath: string }): ReturnToTarget {
  const returnTo = route.fullPath;
  if (typeof target === "string") {
    const question = target.indexOf("?");
    const path = question < 0 ? target : target.slice(0, question);
    const query = Object.fromEntries(new URLSearchParams(question < 0 ? "" : target.slice(question + 1)));
    return { path, query: { ...query, returnTo } };
  }
  const location = target as { path?: string; name?: string; query?: Record<string, unknown>; hash?: string; params?: RouteParamsRawGeneric };
  return {
    path: location.path ?? "",
    query: { ...asQuery(location.query), returnTo },
    ...(location.hash ? { hash: location.hash } : {}),
    ...(location.name ? { name: location.name } : {}),
    ...(location.params ? { params: location.params } : {}),
  };
}

/** Keep an already validated returnTo while rewriting other query fields on the same page. */
export function keepReturnTo<T extends Record<string, unknown>>(query: T, routeQuery: LocationQuery | Record<string, unknown>): T & { returnTo?: string } {
  const resolved = validTeacherReturnTo(queryText(routeQuery.returnTo));
  return resolved ? { ...query, returnTo: resolved } : query;
}

export function readReturnTo(query: LocationQuery | Record<string, unknown>): string | undefined {
  return validTeacherReturnTo(queryText(query.returnTo)) ?? undefined;
}
