import { useLiveSession } from "../session";
import type { KnowledgeCreate, KnowledgeList, KnowledgeNode, KnowledgeUsage, KnowledgeWrite } from "./types";
export function useKnowledgeApi() {
  const session = useLiveSession();
  const path = (id: string) => `/teacher/knowledge-nodes/${encodeURIComponent(id)}`;
  return {
    list: (signal?: AbortSignal) => session.authorizedRequest<KnowledgeList>("/teacher/knowledge-nodes", { signal }),
    get: (id: string, signal?: AbortSignal) => session.authorizedRequest<KnowledgeNode>(path(id), { signal }),
    usage: (id: string, signal?: AbortSignal) => session.authorizedRequest<KnowledgeUsage>(`${path(id)}/usage`, { signal }),
    create: (body: KnowledgeCreate) => session.authorizedRequest<KnowledgeNode>("/teacher/knowledge-nodes", { method: "POST", body }),
    update: (id: string, body: KnowledgeWrite, expectedUpdatedAt: string) => session.authorizedRequest<KnowledgeNode>(path(id), { method: "PATCH", body: { ...body, expectedUpdatedAt } }),
  };
}
