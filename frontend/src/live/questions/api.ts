import { LiveApiError } from "../http";
import { assertRecognitionAvailable, RECOGNITION_ARCHIVED } from "../recognitions/archive";
import { validQuality } from "../recognitions/quality";
import { useLiveSession } from "../session";
import type { QuestionBody, DraftQuestionBody, QuestionDetail, QuestionFilters, QuestionPage, MediaUpload } from "./types";
import { validImportMatching } from "../question-imports/api";
function checked(record: QuestionDetail): QuestionDetail {
  if (record?.importMatching != null && !validImportMatching(record.importMatching)) throw new LiveApiError(200, "INVALID_RESPONSE", "知识点匹配上下文不完整，请重新读取核对，勿重复保存。");
  if (RECOGNITION_ARCHIVED && record?.recognition) {
    const { recognition: _archivedContext, ...question } = record;
    return question as QuestionDetail;
  }
  if (record?.recognition && (!validQuality(record.recognition.quality) || !validQuality(record.recognition.suggestedQuality))) throw new LiveApiError(200, "INVALID_RESPONSE", "题目质量记录不完整，请重新读取核对；勿重复保存。");
  return record;
}
export function useQuestionApi() {
  const session = useLiveSession();
  const path = (id: string) => `/teacher/questions/${encodeURIComponent(id)}`;
  return {
    catalog(signal?: AbortSignal, subject?: string) {
      const scope = subject ? `?${new URLSearchParams({ subject, status: "active" })}` : "";
      return session.authorizedRequest<{ pointIds: string[] }>(`/teacher/questions/catalog${scope}`, { signal });
    },
    list(filters: QuestionFilters, signal?: AbortSignal) {
      const query = new URLSearchParams();
      Object.entries(filters).forEach(([key, value]) => { if (value !== undefined && value !== "") query.set(key, Array.isArray(value) ? value.join(",") : String(value)); });
      return session.authorizedRequest<QuestionPage>(`/teacher/questions?${query}`, { signal });
    },
    get: async (id: string, signal?: AbortSignal) => checked(await session.authorizedRequest<QuestionDetail>(path(id), { signal })),
    create: (body: QuestionBody | DraftQuestionBody) => session.authorizedRequest<QuestionDetail>("/teacher/questions", { method: "POST", body }),
    async update(id: string, body: QuestionBody | DraftQuestionBody, expectedUpdatedAt: string) {
      if ("qualityReview" in body && body.qualityReview) assertRecognitionAvailable();
      const record = checked(await session.authorizedRequest<QuestionDetail>(path(id), { method: "PUT", body: { ...body, expectedUpdatedAt } }));
      if ("qualityReview" in body && body.qualityReview && !record.recognition?.quality) throw new LiveApiError(200, "INVALID_RESPONSE", "保存结果缺少质量核对记录，请只重新读取确认。");
      return record;
    },
    status: (id: string, status: "active" | "archived", expectedUpdatedAt: string) => session.authorizedRequest<QuestionDetail>(`${path(id)}/status`, { method: "PATCH", body: { status, expectedUpdatedAt } }),
    delete: (id: string, expectedUpdatedAt: string) => session.authorizedRequest<{ id: string; deleted: boolean }>(`${path(id)}?expectedUpdatedAt=${encodeURIComponent(expectedUpdatedAt)}`, { method: "DELETE" }),
    upload(file: File) { const body = new FormData(); body.append("file", file); return session.authorizedRequest<MediaUpload>("/teacher/media", { method: "POST", body }); },
    image: (mediaId: string, signal?: AbortSignal) => session.authorizedRequest<Blob>(`/media/${encodeURIComponent(mediaId)}/content`, { responseType: "blob", signal }),
  };
}
