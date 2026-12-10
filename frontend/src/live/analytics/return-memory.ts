import type { LocationQuery } from "vue-router";
import { analysisLocation, analysisQuery } from "./location";
import type { AnalysisReturnOrigin } from "./student-link";
import { validId } from "../papers/model";

const storageKey = "qingjuan.paper-analysis.return";
export interface AnalysisScrollMemory {
  window: number;
  scores: number;
  matrix: number;
  questions: number;
}
export interface AnalysisReturnMemory {
  taskId: string;
  location: Record<string, string>;
  focusTaskStudentId: string;
  origin: AnalysisReturnOrigin;
  scrolls: AnalysisScrollMemory;
  scorePages: number;
  detailPages: number;
  pending: boolean;
}
interface KeyValueStore { getItem(key: string): string | null; setItem(key: string, value: string): void }

const origins = new Set<AnalysisReturnOrigin>(["scores", "matrix", "dialog", "inspector", "losses"]);
const finite = (value: unknown) => typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= 1_000_000;
const pages = (value: unknown) => typeof value === "number" && Number.isInteger(value) && value >= 1 && value <= 40;

export function sameAnalysisLocation(query: LocationQuery, saved: Record<string, string>) {
  return JSON.stringify(analysisQuery(analysisLocation(query))) === JSON.stringify(analysisQuery(analysisLocation(saved)));
}

export function parseAnalysisReturn(value: unknown): AnalysisReturnMemory | null {
  if (!value || typeof value !== "object") return null;
  const memory = value as AnalysisReturnMemory;
  const scrolls = memory.scrolls;
  if (!validId(memory.taskId) || !validId(memory.focusTaskStudentId) || !origins.has(memory.origin) || memory.pending !== true && memory.pending !== false) return null;
  if (!scrolls || !finite(scrolls.window) || !finite(scrolls.scores) || !finite(scrolls.matrix) || !finite(scrolls.questions)) return null;
  if (!pages(memory.scorePages) || !pages(memory.detailPages) || !memory.location || typeof memory.location !== "object" || Array.isArray(memory.location)) return null;
  if (Object.values(memory.location).some(item => typeof item !== "string" || item.length > 200)) return null;
  return memory;
}

export function writeAnalysisReturn(store: KeyValueStore, memory: AnalysisReturnMemory) {
  store.setItem(storageKey, JSON.stringify(memory));
}

export function readAnalysisReturn(store: KeyValueStore, taskId: string, query: LocationQuery): AnalysisReturnMemory | null {
  const raw = store.getItem(storageKey);
  if (!raw || raw.length > 8000) return null;
  let parsed: unknown;
  try { parsed = JSON.parse(raw); } catch { return null; }
  const memory = parseAnalysisReturn(parsed);
  if (!memory || memory.taskId !== taskId || !sameAnalysisLocation(query, memory.location)) return null;
  return memory;
}

function browserHistory(): { state: unknown; replaceState: (data: unknown, unused: string) => void } | null {
  return typeof history === "undefined" ? null : history;
}

export function rememberAnalysisReturn(memory: AnalysisReturnMemory) {
  try { writeAnalysisReturn(sessionStorage, memory); } catch { /* private mode keeps the history entry */ }
  const currentHistory = browserHistory();
  if (!currentHistory) return;
  try {
    const current = currentHistory.state && typeof currentHistory.state === "object" ? currentHistory.state : {};
    currentHistory.replaceState({ ...current, qingjuanAnalysisReturn: memory }, "");
  } catch { /* the session copy still restores the return button's navigation */ }
}

export function pendingAnalysisReturn(taskId: string, query: LocationQuery): AnalysisReturnMemory | null {
  const currentHistory = browserHistory();
  const fromHistory = parseAnalysisReturn(currentHistory && typeof currentHistory.state === "object" && currentHistory.state ? (currentHistory.state as { qingjuanAnalysisReturn?: unknown }).qingjuanAnalysisReturn : null);
  if (fromHistory?.pending && fromHistory.taskId === taskId && sameAnalysisLocation(query, fromHistory.location)) return fromHistory;
  try {
    const stored = readAnalysisReturn(sessionStorage, taskId, query);
    return stored?.pending ? stored : null;
  } catch { return null; }
}

export function settleAnalysisReturn(memory: AnalysisReturnMemory) {
  const next = { ...memory, pending: false };
  try { writeAnalysisReturn(sessionStorage, next); } catch { /* highlight already shown */ }
  const currentHistory = browserHistory();
  if (!currentHistory || !currentHistory.state || typeof currentHistory.state !== "object") return;
  if (!("qingjuanAnalysisReturn" in currentHistory.state)) return;
  try { currentHistory.replaceState({ ...currentHistory.state, qingjuanAnalysisReturn: next }, ""); } catch { /* session copy is already settled */ }
}
