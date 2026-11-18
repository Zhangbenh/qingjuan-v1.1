import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { effectScope, nextTick, reactive, ref, type EffectScope } from "vue";
import { LiveApiError, StaleSessionError } from "../src/live/http";
import type { KnowledgeNode, KnowledgeUsage } from "../src/live/knowledge/types";
const ctx = vi.hoisted(() => ({ route: {} as any, session: {} as any, api: {} as any, questions: {} as any, replace: vi.fn(), push: vi.fn(), confirm: vi.fn(), routeUpdate: undefined as any, guard: {} as any }));
vi.mock("vue-router", () => ({ useRoute: () => ctx.route, useRouter: () => ({ replace: ctx.replace, push: ctx.push }), onBeforeRouteUpdate: (fn: any) => { ctx.routeUpdate = fn; } }));
vi.mock("element-plus", () => ({ ElMessageBox: { confirm: ctx.confirm } }));
vi.mock("../src/live/session", () => ({ useLiveSession: () => ctx.session }));
vi.mock("../src/live/knowledge/api", () => ({ useKnowledgeApi: () => ctx.api }));
vi.mock("../src/live/questions/api", () => ({ useQuestionApi: () => ctx.questions }));
vi.mock("../src/live/roster/draft-guard", () => ({ useDraftGuard: (_dirty: any, _saving: any, save: any, discard: any) => { ctx.guard = { allow: vi.fn().mockResolvedValue(true), pending: ref(false), visible: ref(false), settle: vi.fn(), save, discard }; return ctx.guard; } }));
import { useKnowledgeManagement } from "../src/live/knowledge/management-flow";
const id = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const time = "2026-11-12T00:00:00.123456Z", newer = "2026-11-12T00:01:00.654321Z";
const point = (): KnowledgeNode => ({ id: id(4), parentId: id(3), nodeType: "point", name: "原知识点", sortOrder: 7, status: "active", effectiveActive: true, selectable: true, updatedAt: time, createdAt: time, contentScope: "project_extension", description: "原说明", boundary: "原边界", sourceRefs: [{ title: "原来源", url: "https://example.org", location: "第8页" }] });
const usage = (): KnowledgeUsage => ({ nodeId: id(4), nodeUpdatedAt: time, asOf: time, coveredPointCount: 1, selectablePointCount: 1, myQuestions: { active: 1, archived: 1, total: 2 }, catalogQuestions: { active: 2, archived: 1, total: 3 } });
let scope: EffectScope;
beforeEach(() => {
  vi.spyOn(console, "warn").mockImplementation(() => {}); ctx.confirm.mockReset().mockResolvedValue(true); ctx.replace.mockReset().mockResolvedValue(undefined); ctx.push.mockReset().mockResolvedValue(undefined);
  ctx.route = reactive({ query: { nodeId: id(4) }, path: "/live/teacher/knowledge" });
  ctx.session = reactive({ principalKey: "teacher:teacher", user: { id: "teacher" }, checking: false, error: "", busy: false, scopeEpoch: 1 });
  ctx.api = { list: vi.fn().mockResolvedValue({ items: [point()], permissions: { canManage: true } }), get: vi.fn().mockResolvedValue(point()), usage: vi.fn().mockResolvedValue(usage()), create: vi.fn(), update: vi.fn().mockResolvedValue({ ...point(), updatedAt: newer }) };
  ctx.questions = { list: vi.fn().mockResolvedValue({ items: [], page: 1, pageSize: 20, total: 0 }), get: vi.fn() };
  scope = effectScope();
});
afterEach(() => { scope.stop(); vi.restoreAllMocks(); });
async function flush() { await Promise.resolve(); await Promise.resolve(); await nextTick(); await Promise.resolve(); }
async function use() { const flow = scope.run(useKnowledgeManagement)!; await flush(); return flow; }
describe("知识目录写入保护", () => {
  it("同身份迟到POST结果进入未知状态，保留草稿并阻止直接重复提交", async () => {
    const flow = await use(); await flow.beginCreate("book"); Object.assign(flow.draft, { name: "新册书", subject: "科学", publisher: "出版社", edition: "新版" });
    ctx.api.create.mockRejectedValue(new StaleSessionError());
    expect(await flow.save()).toBe(false); expect(flow.uncertain.value).toBe(true); expect(flow.draft.name).toBe("新册书"); expect(flow.editor.value).toBe("create");
    expect(await flow.save()).toBe(false); expect(ctx.api.create).toHaveBeenCalledTimes(1);
    await flow.loadCatalog(); expect(flow.uncertainChecked.value).toBe(true); flow.acknowledgeUncertain(); expect(flow.uncertain.value).toBe(false);
  });
  it("编辑409保留旧令牌及草稿，焦点读取新详情不偷换编辑基线", async () => {
    const flow = await use(); await flow.beginEdit(); flow.draft.description = "未保存说明";
    ctx.api.get.mockResolvedValue({ ...point(), description: "他窗修改", updatedAt: newer }); await flow.loadSelected();
    ctx.api.update.mockRejectedValue(new LiveApiError(409, "UPDATE_CONFLICT", "冲突")); expect(await flow.save()).toBe(false);
    expect(ctx.api.update).toHaveBeenCalledWith(id(4), expect.objectContaining({ description: "未保存说明", boundary: "原边界" }), time);
    expect(flow.draft.description).toBe("未保存说明"); expect(flow.editorErrorCode.value).toBe("UPDATE_CONFLICT"); expect(flow.uncertain.value).toBe(false);
  });
  it("启停从同份服务器详情构造完整写入，保留说明边界来源与顺序", async () => {
    const flow = await use(); await flow.toggleStatus();
    expect(ctx.api.update).toHaveBeenCalledWith(id(4), { name: "原知识点", sortOrder: 7, status: "inactive", contentScope: "project_extension", description: "原说明", boundary: "原边界", sourceRefs: [{ title: "原来源", url: "https://example.org", location: "第8页" }] }, time);
    const payload = ctx.api.update.mock.calls[0][1]; expect(payload).not.toHaveProperty("id"); expect(payload).not.toHaveProperty("nodeType");
  });
  it("详情和影响统计版本不一致时不确认、不提交；读取失败不谎称已提交", async () => {
    const flow = await use(); ctx.api.usage.mockResolvedValue({ ...usage(), nodeUpdatedAt: newer }); await flow.toggleStatus();
    expect(ctx.confirm).not.toHaveBeenCalled(); expect(ctx.api.update).not.toHaveBeenCalled(); expect(flow.detailError.value).toContain("已更新");
    ctx.api.get.mockRejectedValue(new LiveApiError(503, "DEPENDENCY_UNAVAILABLE", "读取失败")); await flow.toggleStatus(); expect(flow.detailError.value).not.toContain("结果尚未确认");
  });
  it("确认启停期间切换用户或节点时，不以新身份提交旧动作", async () => {
    const flow = await use(); ctx.confirm.mockImplementation(async () => { ctx.session.principalKey = "other:teacher"; return true; }); await flow.toggleStatus(); expect(ctx.api.update).not.toHaveBeenCalled();
  });
  it("保存已提交关闭抽屉后内部导航不递归调用未保存guard", async () => {
    const flow = await use(); await flow.beginEdit(); flow.draft.name = "修改名称"; expect(await flow.save()).toBe(true);
    ctx.guard.allow.mockClear(); expect(await ctx.routeUpdate({ query: { nodeId: id(9) } }, { query: { nodeId: id(4) } })).toBe(true); expect(ctx.guard.allow).not.toHaveBeenCalled();
  });
});
