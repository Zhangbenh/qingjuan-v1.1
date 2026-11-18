import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { effectScope, nextTick, reactive, ref, type EffectScope } from "vue";
const ctx = vi.hoisted(() => ({ route: {} as any, session: {} as any, api: {} as any, request: vi.fn(), knowledge: vi.fn() }));
vi.mock("vue-router", () => ({ useRoute: () => ctx.route, useRouter: () => ({ replace: vi.fn(), push: vi.fn() }), onBeforeRouteUpdate: vi.fn() }));
vi.mock("element-plus", () => ({ ElMessageBox: { confirm: vi.fn().mockResolvedValue(true) } }));
vi.mock("../src/live/session", () => ({ useLiveSession: () => ctx.session }));
vi.mock("../src/live/questions/api", () => ({ useQuestionApi: () => ctx.api }));
vi.mock("../src/live/knowledge/api", () => ({ useKnowledgeApi: () => ({ list: ctx.knowledge }) }));
vi.mock("../src/live/roster/draft-guard", () => ({ useDraftGuard: () => ({ allow: vi.fn(), pending: ref(false), visible: ref(false), settle: vi.fn() }) }));
import { useQuestionEditor } from "../src/live/questions/editor-flow";
import { RECOGNITION_ARCHIVED } from "../src/live/recognitions/archive";
import { useRecognitionApi } from "../src/live/recognitions/api";
const id = "00000000-0000-4000-8000-000000000001", stamp = "2026-11-16T00:00:00Z";
function question(): any {
  return { id, status: "draft", defaultScore: 5, content: { subject: "科学", questionType: "single", stem: [{ type: "text", text: "人工校对" }], options: [{ id: "A", content: [{ type: "text", text: "甲" }] }, { id: "B", content: [{ type: "text", text: "乙" }] }], blankCount: 0, referenceAnswer: "A", rubric: "", knowledgePointIds: [id] }, createdAt: stamp, updatedAt: stamp, createdBy: id, allowedActions: ["read", "edit", "activate"], recognition: { jobId: id, fileId: id, quality: { status: "blocked" }, latestResult: null, suggestions: [] } };
}
let scope: EffectScope;
beforeEach(() => {
  vi.spyOn(console, "warn").mockImplementation(() => {});
  ctx.route = reactive({ params: { questionId: id }, query: { status: "draft" }, path: `/live/teacher/questions/${id}/edit` });
  ctx.session = reactive({ principalKey: "teacher:1", user: { id }, scopeEpoch: 1, checking: false, busy: false, error: "", state: { authenticated: true }, authorizedRequest: ctx.request });
  ctx.api = { get: vi.fn().mockResolvedValue(question()), update: vi.fn(), status: vi.fn() };
  ctx.request.mockReset(); ctx.knowledge.mockReset(); scope = effectScope();
});
afterEach(() => { scope.stop(); vi.restoreAllMocks(); });
async function editor() { const f = scope.run(useQuestionEditor)!; await Promise.resolve(); await nextTick(); return f; }
describe("图片识题归档后的前端边界", () => {
  it("默认归档，直接调用识题客户端也不发送网络请求", () => {
    expect(RECOGNITION_ARCHIVED).toBe(true);
    expect(() => useRecognitionApi()).toThrow("图片识题已归档");
    expect(ctx.request).not.toHaveBeenCalled();
  });
  it("历史来源草稿沿用普通手工保存和完整确认，不发送质量记录", async () => {
    const f = await editor(); expect(f.canActivateQuality.value).toBe(true);
    const saved = question(); saved.updatedAt = "2026-11-16T00:00:01Z";
    ctx.api.update.mockResolvedValue(saved); ctx.api.status.mockResolvedValue({ ...saved, status: "active" });
    await f.activate();
    expect(ctx.api.update.mock.calls[0][1]).not.toHaveProperty("qualityReview");
    expect(ctx.api.status).toHaveBeenCalledWith(id, "active", saved.updatedAt);
  });
  it("归档的识别建议和原图裁图不能改动手工题面", async () => {
    const f = await editor(), before = JSON.stringify(f.draft);
    await f.applySuggestions([id]);
    expect(await f.addCrop({ file: new File(["fixture"], "crop.png"), target: "stem", replacement: "" })).toBe(false);
    expect(JSON.stringify(f.draft)).toBe(before);
    expect(ctx.knowledge).not.toHaveBeenCalled(); expect(ctx.api.update).not.toHaveBeenCalled();
  });
});
