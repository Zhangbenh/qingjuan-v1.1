import { useLiveSession } from "../session";
import type { AnswerValue, Receipt, ReceiptReview, SavedAnswer, StudentFilters, StudentPage, StudentView, SubmissionStatus, VersionEntry } from "./types";
export function useStudentApi() {
  const session = useLiveSession(), path = (id: string) => `/student/tasks/${encodeURIComponent(id)}`;
  return {
    list(filters: StudentFilters, signal?: AbortSignal) { const query = new URLSearchParams(); Object.entries(filters).forEach(([k,v]) => { if (v !== undefined && v !== "") query.set(k,String(v)); }); return session.authorizedRequest<StudentPage>(`/student/tasks?${query}`, { signal }); },
    get: (id: string, signal?: AbortSignal) => session.authorizedRequest<StudentView>(path(id), { signal }),
    start: (id: string) => session.authorizedRequest<StudentView>(`${path(id)}/start`, { method: "POST" }),
    save: (id: string, item: string, answerContent: AnswerValue, expectedVersion: number) => session.authorizedRequest<SavedAnswer>(`${path(id)}/answers/${encodeURIComponent(item)}`, { method: "PUT", body: { answerContent, expectedVersion } }),
    submit: (id: string, answerVersions: VersionEntry[]) => session.authorizedRequest<Receipt>(`${path(id)}/submit`, { method: "POST", body: { answerVersions } }),
    submissionStatus: (id: string, signal?: AbortSignal) => session.authorizedRequest<SubmissionStatus>(`${path(id)}/submission-status`, { signal }),
    receipt: (id: string, signal?: AbortSignal) => session.authorizedRequest<Receipt>(`${path(id)}/receipt`, { signal }),
    receiptReview: (id: string, signal?: AbortSignal) => session.authorizedRequest<ReceiptReview>(`${path(id)}/receipt?includeReview=true&includeReviewPath=true`, { signal }),
  };
}
