import { describe, expect, it, vi } from "vitest";
const ctx = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../src/live/session", () => ({ useLiveSession: () => ({ authorizedRequest: ctx.request }) }));
import { useWorkbenchApi } from "../src/live/workbench/api";

describe("教师工作台请求边界", () => {
  it("只使用A05固定两个数量参数，复用真实会话请求与取消信号", async () => {
    const signal = new AbortController().signal; ctx.request.mockResolvedValue({});
    await useWorkbenchApi().get(signal);
    expect(ctx.request).toHaveBeenCalledExactlyOnceWith("/teacher/dashboard?recentLimit=5&pendingLimit=5", { signal });
  });
});
