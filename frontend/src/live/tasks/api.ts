import { useLiveSession } from "../session";
import type { TaskFilters, TaskPage, TaskDetail, PublishBody, PublishResult, CollectionFilters, CollectionPage, CloseResult } from "./types";
export function taskQuery(values: object) {
  const query = new URLSearchParams(); Object.entries(values).forEach(([key, value]) => { if (value !== undefined && value !== "") query.set(key, String(value)); }); return query.toString();
}
export function useTaskApi() {
  const session = useLiveSession(), path = (id: string) => `/teacher/tasks/${encodeURIComponent(id)}`;
  return {
    list: (filters: TaskFilters, signal?: AbortSignal) => session.authorizedRequest<TaskPage>(`/teacher/tasks?${taskQuery({ ...filters, status: filters.status === "all" ? undefined : filters.status, gradeScope: filters.gradeLevel || filters.gradeScope !== "teaching" ? undefined : filters.gradeScope })}`, { signal }),
    get: (id: string, signal?: AbortSignal) => session.authorizedRequest<TaskDetail>(path(id), { signal }),
    publish: (body: PublishBody) => session.authorizedRequest<PublishResult>("/teacher/tasks", { method: "POST", body }),
    close: (id: string) => session.authorizedRequest<CloseResult>(`${path(id)}/close`, { method: "POST" }),
    collection: (id: string, filters: CollectionFilters, signal?: AbortSignal) => session.authorizedRequest<CollectionPage>(`${path(id)}/collection?${taskQuery(filters)}`, { signal }),
  };
}
