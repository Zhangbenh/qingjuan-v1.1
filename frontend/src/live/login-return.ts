import type { RouteLocationNormalized } from "vue-router";
import { locationFromQuery, queryFromLocation } from "./grading/model";
import { liveHome } from "./home";
import { importReviewQuery } from "./questions/import-return";

const importsPath = "/live/teacher/questions/imports";
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const states = new Set(["queued", "running", "completed", "partially_failed", "failed"]);
const unsafe = /[\\\u0000-\u001f\u007f]/;
const positive = (value: string | undefined, maximum: number) => !!value && /^[1-9][0-9]*$/.test(value) && Number.isSafeInteger(Number(value)) && Number(value) <= maximum;

/** Login recovery is limited to import review, never an arbitrary redirect. */
export function importLoginReturn(value: unknown): string | undefined {
  if (typeof value !== "string" || !value || value.length > 4096 || unsafe.test(value) || value.includes("#")) return;
  const question = value.indexOf("?");
  const path = question < 0 ? value : value.slice(0, question);
  const isList = path === importsPath;
  if (!isList && !(path.startsWith(`${importsPath}/`) && uuid.test(path.slice(importsPath.length + 1)))) return;
  const values = Object.create(null) as Record<string, string>;
  const input = new URLSearchParams(question < 0 ? "" : value.slice(question + 1));
  for (const key of input.keys()) {
    const all = input.getAll(key);
    if (all.length === 1 && !unsafe.test(all[0]!)) values[key] = all[0]!;
  }
  const query: Record<string, string> = {};
  if (isList) {
    if (positive(values.page, 100000)) query.page = values.page!;
    if (positive(values.pageSize, 100)) query.pageSize = values.pageSize!;
    if (values.bookId && uuid.test(values.bookId)) query.bookId = values.bookId;
    if (values.status && states.has(values.status)) query.status = values.status;
  } else Object.assign(query, importReviewQuery(values));
  const encoded = new URLSearchParams(query).toString();
  return encoded ? `${path}?${encoded}` : path;
}

/** Role checks still run on the destination; a return hint never grants access. */
export function liveLoginDestination(role: "teacher" | "student", value: unknown, recoveryPath?: string): string {
  return recoveryPath ?? (role === "teacher" ? importLoginReturn(value) ?? liveHome(role) : liveHome(role));
}

export function businessLoginReturn(route: Pick<RouteLocationNormalized, "path" | "query">, role: "teacher" | "student"): string | undefined {
  const pattern = role === "student" ? /^\/live\/student\/tasks\/([^/]+)\/answer\/?$/i : /^\/live\/teacher\/tasks\/([^/]+)\/grading\/?$/i;
  const taskId = pattern.exec(route.path)?.[1];
  if (!taskId || !uuid.test(taskId)) return;
  const path = `/live/${role}/tasks/${taskId.toLowerCase()}/${role === "student" ? "answer" : "grading"}`;
  const query = new URLSearchParams();
  if (role === "student") {
    const item = route.query.q;
    if (typeof item === "string" && uuid.test(item)) query.set("q", item);
  } else {
    for (const [key, value] of Object.entries(queryFromLocation(locationFromQuery(route.query)))) query.set(key, value);
  }
  const encoded = query.toString();
  return encoded ? `${path}?${encoded}` : path;
}

export function liveLoginRedirect(currentPath: string, reason?: string) {
  const returnTo = importLoginReturn(currentPath);
  return { path: "/live/login", query: { ...(reason ? { reason } : {}), ...(returnTo ? { returnTo } : {}) } };
}
