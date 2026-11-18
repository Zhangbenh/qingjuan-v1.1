import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { effectScope, nextTick, reactive, type EffectScope } from "vue";
import { LiveApiError } from "../src/live/http";
import { newer, task, uuid } from "./task-support";
const ctx = vi.hoisted(() => ({ route: {} as any, session: {} as any, api: {} as any, confirm: vi.fn() }));
vi.mock("vue-router", () => ({ useRoute: () => ctx.route }));
vi.mock("element-plus", () => ({ ElMessageBox: { confirm: ctx.confirm } }));
vi.mock("../src/live/session", () => ({ useLiveSession: () => ctx.session }));
vi.mock("../src/live/tasks/api", () => ({ useTaskApi: () => ctx.api }));
vi.mock("../src/live/papers/api", () => ({ usePaperApi: () => ({}) }));
import { useTaskDetail } from "../src/live/tasks/detail-flow";
let scope: EffectScope;
beforeEach(() => {
  vi.spyOn(console, "warn").mockImplementation(() => {});
  ctx.route = reactive({ params: { taskId: uuid(20) } });
  ctx.session = reactive({ user: { id: uuid(1) }, checking: false, error: "", scopeEpoch: 1 });
  ctx.api = { get: vi.fn().mockResolvedValue(task()), close: vi.fn().mockResolvedValue({ taskId: uuid(20), status: "closed", closedAt: newer }) };
  ctx.confirm.mockResolvedValue(true); scope = effectScope();
});
afterEach(() => { scope.stop(); vi.restoreAllMocks(); });
it("手动结束已确认后，刷新失败仍立即显示已结束而非旧开放状态", async () => {
  const flow = scope.run(useTaskDetail)!; await Promise.resolve(); await nextTick();
  expect(flow.availability.value).toBe("active");
  ctx.api.get.mockRejectedValue(new LiveApiError(503, "DEPENDENCY_UNAVAILABLE", "read failed"));
  await flow.closeTask();
  expect(flow.task.value).toMatchObject({ status: "closed", availability: "closed", closedAt: newer });
  expect(flow.availability.value).toBe("closed"); expect(flow.error.value).toContain("任务已结束");
  await flow.closeTask(); expect(ctx.api.close).toHaveBeenCalledTimes(1);
});
