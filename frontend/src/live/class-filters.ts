import type { LocationQuery } from "vue-router";
import type { ClassFilters } from "./types";

function text(value: LocationQuery[string]) { return typeof value === "string" ? value : ""; }
function positive(value: LocationQuery[string], fallback: number, maximum = Number.MAX_SAFE_INTEGER) {
  const raw = text(value);
  if (!/^[1-9][0-9]*$/.test(raw)) return fallback;
  const n = Number(raw);
  return Number.isSafeInteger(n) && n <= maximum ? n : fallback;
}
export function validSchoolYear(value: string) {
  return /^[0-9]{4}-[0-9]{4}$/.test(value) && Number(value.slice(5)) === Number(value.slice(0, 4)) + 1;
}
export function classFiltersFromQuery(query: LocationQuery): ClassFilters {
  const schoolYear = text(query.schoolYear);
  const gradeLevel = positive(query.gradeLevel, 0, 12);
  const status = text(query.status);
  const scope = text(query.scope);
  return {
    page: positive(query.page, 1),
    pageSize: positive(query.pageSize, 20, 100),
    keyword: text(query.keyword).slice(0, 100),
    ...(validSchoolYear(schoolYear) ? { schoolYear } : {}),
    ...(gradeLevel ? { gradeLevel } : {}),
    status: status === "archived" || status === "all" ? status : "active",
    scope: scope === "managed" || scope === "teaching" ? scope : "visible",
  };
}
export function classFiltersQuery(filters: ClassFilters): Record<string, string> {
  return Object.fromEntries(Object.entries(filters).filter(([, value]) => value !== undefined && value !== "").map(([key, value]) => [key, String(value)]));
}
