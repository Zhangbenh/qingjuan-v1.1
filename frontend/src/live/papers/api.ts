import { useLiveSession } from "../session";
import type { AutoAssemblyDraw, AutoAssemblyDrawBody, AutoAssemblyMastery, AutoAssemblyMasteryBody, AutoAssemblyScope, AutoAssemblyScopeBody, PaperBody, PaperDetail, PaperFilters, PaperPage, PaperSaveResult } from "./types";
export function usePaperApi() {
  const session = useLiveSession();
  const path = (id: string) => `/teacher/papers/${encodeURIComponent(id)}`;
  return {
    list(filters: PaperFilters, signal?: AbortSignal) {
      const query = new URLSearchParams();
      Object.entries(filters).forEach(([key, value]) => { if (value !== undefined && value !== "" && !(key === "gradeScope" && (filters.gradeLevel || value !== "teaching"))) query.set(key, String(value)); });
      return session.authorizedRequest<PaperPage>(`/teacher/papers?${query}`, { signal });
    },
    get: (id: string, signal?: AbortSignal) => session.authorizedRequest<PaperDetail>(path(id), { signal }),
    create: (body: PaperBody) => session.authorizedRequest<PaperSaveResult>("/teacher/papers", { method: "POST", body }),
    update: (id: string, body: PaperBody, expectedUpdatedAt: string) => session.authorizedRequest<PaperSaveResult>(path(id), { method: "PUT", body: { ...body, expectedUpdatedAt } }),
    copy: (id: string, expectedUpdatedAt: string, title?: string) => session.authorizedRequest<PaperDetail>(`${path(id)}/copy`, { method: "POST", body: { expectedUpdatedAt, ...(title === undefined ? {} : { title }) } }),
    archive: (id: string, expectedUpdatedAt: string) => session.authorizedRequest<PaperDetail>(`${path(id)}/status`, { method: "PATCH", body: { status: "archived", expectedUpdatedAt } }),
    remove: (id: string, expectedUpdatedAt: string) => session.authorizedRequest<{ paperId: string; deleted: true }>(`${path(id)}?${new URLSearchParams({ expectedUpdatedAt })}`, { method: "DELETE" }),
    assemblyScope: (body: AutoAssemblyScopeBody, signal?: AbortSignal) => session.authorizedRequest<AutoAssemblyScope>("/teacher/papers/auto-assembly/scope", { method: "POST", body, signal }),
    assemblyDraw: (body: AutoAssemblyDrawBody, signal?: AbortSignal) => session.authorizedRequest<AutoAssemblyDraw>("/teacher/papers/auto-assembly/draw", { method: "POST", body, signal }),
    assemblyMastery: (body: AutoAssemblyMasteryBody, signal?: AbortSignal) => session.authorizedRequest<AutoAssemblyMastery>("/teacher/papers/auto-assembly/mastery", { method: "POST", body, signal }),
  };
}
