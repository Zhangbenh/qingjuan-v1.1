import { learningGeneration } from "../memory";
import { listQuery, studentFilters, studentListPath } from "./location";
import type { StudentFilters } from "./types";
let remembered: { owner: string; generation: number; query: Record<string, string> } | null = null;
export function rememberStudentQuery(owner: string | null, filters: StudentFilters, generation: number) {
  if (owner?.endsWith(":teacher") && generation === learningGeneration()) remembered = { owner, generation, query: listQuery(filters) };
}
export function studentListTarget(owner: string | null) { return { path: studentListPath, query: remembered?.owner === owner && remembered?.generation === learningGeneration() ? listQuery(studentFilters(remembered.query)) : {} }; }
