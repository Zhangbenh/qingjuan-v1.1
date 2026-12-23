import type { LocationQuery } from "vue-router";
import { useRosterApi } from "./roster/api";
import type { ClassSummary } from "./types";

export type GradeScope = "teaching" | "all";
export type GradeChoice = number | "teaching" | "";

export interface TaughtScope {
  classes: ClassSummary[];
  classIds: string[];
  grades: number[];
}

const text = (value: LocationQuery[string]) => (typeof value === "string" ? value : "");
const gradeNumber = (value: unknown) => {
  const raw = typeof value === "string" ? value : typeof value === "number" ? String(value) : "";
  return /^[1-9][0-9]*$/.test(raw) && Number(raw) <= 12 ? Number(raw) : 0;
};

export function uniqueSortedGrades(values: number[]) {
  return [...new Set(values.filter((grade) => grade >= 1 && grade <= 12))].sort((a, b) => a - b);
}

export function taughtScopeFromClasses(classes: ClassSummary[]): TaughtScope {
  return {
    classes,
    classIds: classes.map((item) => item.id),
    grades: uniqueSortedGrades(classes.map((item) => item.gradeLevel)),
  };
}

export async function loadTaughtScope(signal?: AbortSignal): Promise<TaughtScope> {
  const roster = useRosterApi();
  const first = await roster.listClasses({ page: 1, pageSize: 100, keyword: "", status: "active", scope: "teaching" }, signal);
  const items = [...first.items];
  const pages = Math.min(Math.ceil(first.total / first.pageSize), 10);
  for (let page = 2; page <= pages; page += 1) {
    const next = await roster.listClasses({ page, pageSize: 100, keyword: "", status: "active", scope: "teaching" }, signal);
    items.push(...next.items);
  }
  return taughtScopeFromClasses(items);
}

export function explicitGradeChoice(query: LocationQuery): boolean {
  return gradeNumber(query.gradeLevel) > 0 || query.gradeScope === "teaching" || query.gradeScope === "all";
}

export function parseGradeChoice(query: LocationQuery): { gradeLevel?: number; gradeScope?: GradeScope } {
  const gradeLevel = gradeNumber(query.gradeLevel);
  if (gradeLevel) return { gradeLevel };
  if (query.gradeScope === "teaching" || query.gradeScope === "all") return { gradeScope: query.gradeScope };
  return {};
}

export function defaultGradeChoice(grades: number[]): { gradeLevel?: number; gradeScope?: GradeScope } {
  if (grades.length === 1) return { gradeLevel: grades[0] };
  if (grades.length > 1) return { gradeScope: "teaching" };
  return { gradeScope: "all" };
}

export function gradeChoiceValue(filters: { gradeLevel?: number; gradeScope?: GradeScope }): GradeChoice {
  if (filters.gradeLevel) return filters.gradeLevel;
  if (filters.gradeScope === "teaching") return "teaching";
  return "";
}

export function gradeChoiceQuery(choice: GradeChoice): { gradeLevel?: number; gradeScope?: GradeScope } {
  if (choice === "teaching") return { gradeScope: "teaching" };
  if (typeof choice === "number" && choice >= 1 && choice <= 12) return { gradeLevel: choice };
  return { gradeScope: "all" };
}

export function apiGradeQuery(filters: { gradeLevel?: number; gradeScope?: GradeScope }) {
  if (filters.gradeLevel) return { gradeLevel: filters.gradeLevel };
  if (filters.gradeScope === "teaching") return { gradeScope: "teaching" as const };
  return {};
}

export function preferredTaughtGrade(grades: number[], available: number[]) {
  return grades.find((grade) => available.includes(grade)) ?? available[0];
}

export function preferredTaughtClass<T extends { id?: string; classId?: string }>(
  teaching: T[],
  visible: T[],
) {
  return teaching[0] ?? visible[0];
}

export function queryText(query: LocationQuery, key: string) {
  return text(query[key]);
}
