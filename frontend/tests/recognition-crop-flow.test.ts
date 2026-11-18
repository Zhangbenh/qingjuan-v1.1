// 已归档功能的恢复测试，显式解除本地归档标记，不连接真实识题服务。
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { effectScope, nextTick, reactive, ref, type EffectScope } from "vue";
const ctx = vi.hoisted(() => ({ route: {} as any, session: {} as any, api: {} as any, validate: vi.fn() }));
vi.mock("vue-router", () => ({ useRoute: () => ctx.route, useRouter: () => ({ replace: vi.fn(), push: vi.fn() }), onBeforeRouteUpdate: vi.fn() }));
vi.mock("element-plus", () => ({ ElMessageBox: { confirm: vi.fn().mockResolvedValue(true) } }));
vi.mock("../src/live/session", () => ({ useLiveSession: () => ctx.session }));
vi.mock("../src/live/questions/api", () => ({ useQuestionApi: () => ctx.api }));
vi.mock("../src/live/questions/image-validation", () => ({ validateImageFile: ctx.validate }));
vi.mock("../src/live/knowledge/api", () => ({ useKnowledgeApi: () => ({ list: vi.fn() }) }));
vi.mock("../src/live/roster/draft-guard", () => ({ useDraftGuard: () => ({ allow: vi.fn(), pending: ref(false), visible: ref(false), settle: vi.fn() }) }));
import { useQuestionEditor } from "../src/live/questions/editor-flow";
const id = "00000000-0000-4000-8000-000000000001", timestamp = "2026-11-16T00:00:00Z";
function question() { return { id, status: "draft", defaultScore: null, content: { subject: "科学", questionType: "single", stem: [{ type: "text", text: "原题文字" }, { type: "image", mediaId: "00000000-0000-4000-8000-000000000002" }], options: [{ id: "A", content: [] }], blankCount: 0, referenceAnswer: "A", rubric: "", knowledgePointIds: [] }, updatedAt: timestamp, createdAt: timestamp, createdBy: id, allowedActions: ["read", "edit"], recognition: { jobId: id, fileId: id, itemKey: "image-1", fileName: "原图.png", latestResult: null, suggestions: [] } }; }
const file = () => new File(["fixture"], "选项A配图.png", { type: "image/png" });
let scope: EffectScope;
beforeEach(() => {
  vi.spyOn(console, "warn").mockImplementation(() => {}); ctx.validate.mockReset().mockResolvedValue({ width: 30, height: 60 });
  ctx.route = reactive({ params: { questionId: id }, query: { status: "draft" }, path: `/live/teacher/questions/${id}/edit` });
  ctx.session = reactive({ principalKey: "teacher:1", user: { id }, scopeEpoch: 1, checking: false, busy: false, error: "", state: { authenticated: true } });
  ctx.api = { get: vi.fn().mockResolvedValue(question()), upload: vi.fn() };
  vi.stubGlobal("URL", { createObjectURL: vi.fn().mockReturnValue("blob:crop"), revokeObjectURL: vi.fn() }); scope = effectScope();
});
afterEach(() => { scope.stop(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });
async function use() { const flow = scope.run(useQuestionEditor)!; await Promise.resolve(); await nextTick(); return flow; }
describe("手工裁图只修改当前草稿", () => {
  it("验证后原子替换并变为待保存，不直接上传或保存", async () => { const flow = await use(); expect(await flow.addCrop({ file: file(), target: "option:A", replacement: '["stem",1]' })).toBe(true); expect(flow.draft.content.stem).toEqual([{ type: "text", text: "原题文字" }]); expect(flow.draft.content.options[0]!.content[0]).toMatchObject({ type: "image", assetKey: "local-image-1", alt: "选项A配图" }); expect(flow.assets["local-image-1"]!.status).toBe("ready"); expect(flow.dirty.value).toBe(true); expect(ctx.api.upload).not.toHaveBeenCalled(); });
  it("文件验证失败保留旧图及所有文字", async () => { const flow = await use(), before = JSON.stringify(flow.draft); ctx.validate.mockRejectedValue(new Error("图片损坏")); expect(await flow.addCrop({ file: file(), target: "option:A", replacement: '["stem",1]' })).toBe(false); expect(JSON.stringify(flow.draft)).toBe(before); expect(flow.error.value).toContain("图片损坏"); });
  it("解码期间换人时丢弃裁图，不能把旧原图放入新身份", async () => { const flow = await use(); let finish!: (value: any) => void; ctx.validate.mockImplementation(() => new Promise((resolve) => { finish = resolve; })); const pending = flow.addCrop({ file: file(), target: "option:A", replacement: '["stem",1]' }); ctx.session.principalKey = "teacher:2"; finish({ width: 30, height: 60 }); expect(await pending).toBe(false); expect(flow.draft.content.stem).toHaveLength(2); expect(Object.keys(flow.assets)).toHaveLength(0); });
  it("解码期间编辑了表单时不按过期块位置替换", async () => { const flow = await use(); let finish!: (value: any) => void; ctx.validate.mockImplementation(() => new Promise((resolve) => { finish = resolve; })); const pending = flow.addCrop({ file: file(), target: "option:A", replacement: '["stem",1]' }); flow.draft.content.stem.unshift({ type: "text", text: "新输入" }); finish({ width: 30, height: 60 }); expect(await pending).toBe(false); expect(flow.draft.content.stem).toHaveLength(3); expect(flow.error.value).toContain("已变化"); expect(Object.keys(flow.assets)).toHaveLength(0); });
});

vi.mock("../src/live/recognitions/archive", () => ({ RECOGNITION_ARCHIVED: false, assertRecognitionAvailable: () => {} }));
