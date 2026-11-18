import { taskFilters, toQuery } from "../tasks/model";
import type { TaskFilters } from "../tasks/types";

export const learningTaskPath = "/live/teacher/learning/tasks";
let currentOwner: string | null = null;
let lastQuery: Record<string, string> | null = null;
let generation = 0;

export function learningGeneration() { return generation; }
export function learningIdentity(owner: string | null) {
  if (owner !== currentOwner) { currentOwner = owner; lastQuery = null; generation++; }
}
export function clearLearningMemory() { currentOwner = null; lastQuery = null; generation++; }
export function rememberLearningQuery(owner: string | null, filters: TaskFilters, expectedGeneration: number) {
  if (!owner?.endsWith(":teacher") || owner !== currentOwner || expectedGeneration !== generation) return;
  lastQuery = toQuery(taskFilters(toQuery(filters)));
}
export function learningListTarget(owner: string | null): { path: string; query: Record<string, string> } {
  return { path: learningTaskPath, query: owner && owner === currentOwner && lastQuery ? { ...lastQuery } : {} };
}
