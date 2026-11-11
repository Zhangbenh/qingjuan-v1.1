import { useLiveSession } from "../session";
import type { QuestionBody, QuestionDetail, QuestionFilters, QuestionPage, MediaUpload } from "./types";
export function useQuestionApi() {
  const session = useLiveSession();
  const path = (id: string) => `/teacher/questions/${encodeURIComponent(id)}`;
  return {
    list(filters: QuestionFilters, signal?: AbortSignal) {
      const query = new URLSearchParams();
      Object.entries(filters).forEach(([key, value]) => { if (value !== undefined && value !== "") query.set(key, String(value)); });
      return session.authorizedRequest<QuestionPage>(`/teacher/questions?${query}`, { signal });
    },
    get: (id: string, signal?: AbortSignal) => session.authorizedRequest<QuestionDetail>(path(id), { signal }),
    create: (body: QuestionBody) => session.authorizedRequest<QuestionDetail>("/teacher/questions", { method: "POST", body }),
    update: (id: string, body: QuestionBody, expectedUpdatedAt: string) => session.authorizedRequest<QuestionDetail>(path(id), { method: "PUT", body: { ...body, expectedUpdatedAt } }),
    status: (id: string, status: "active" | "archived", expectedUpdatedAt: string) => session.authorizedRequest<QuestionDetail>(`${path(id)}/status`, { method: "PATCH", body: { status, expectedUpdatedAt } }),
    upload(file: File) { const body = new FormData(); body.append("file", file); return session.authorizedRequest<MediaUpload>("/teacher/media", { method: "POST", body }); },
    image: (mediaId: string, signal?: AbortSignal) => session.authorizedRequest<Blob>(`/media/${encodeURIComponent(mediaId)}/content`, { responseType: "blob", signal }),
  };
}
